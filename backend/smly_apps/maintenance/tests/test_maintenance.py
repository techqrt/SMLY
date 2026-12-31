import datetime as dt
import threading
import time
import uuid
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.db import connection
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from smly.constants import Roles
from smly_apps.access.models import Permission, Role, RolePermission
from smly_apps.audit.models import AuditLog
from smly_apps.finance.models import Fund, LedgerEntry
from smly_apps.maintenance.billing import add_months, apply_late_fees, month_start
from smly_apps.maintenance.models import Bill, BillPayment, MaintenancePlan
from smly_apps.maintenance.tasks import generate_due_bills, run_daily_billing
from smly_apps.notifications.models import Notification
from smly_apps.organizations.dates import today
from smly_apps.organizations.tests.base import SOCIETIES, OrganizationTestCase
from smly_apps.residents.models import Occupancy, Resident
from smly_apps.testsupport.factories import access_token_for, make_member, make_society, make_user
from smly_apps.units.models import Building, Flat, Floor

BASE = "/api/v1/maintenance/"


def make_flats(society, numbers, area=None, flat_type="2BHK") -> list:
    building, _ = Building.objects.get_or_create(society=society, name="A")
    floor, _ = Floor.objects.get_or_create(society=society, building=building, wing=None, number=1)
    return [
        Flat.objects.create(
            society=society, building=building, floor=floor, number=n, area_sqft=area, flat_type=flat_type
        )
        for n in numbers
    ]


class MaintenanceTestCase(OrganizationTestCase):
    def setUp(self):
        super().setUp()
        self.now = today(self.green)
        self.month = month_start(self.now)
        self.flat, self.second = make_flats(self.green, ["101", "102"], area=Decimal("850.50"))
        self.fund = Fund.objects.create(society=self.green, name="Maintenance", fund_type="maintenance")
        self.upkeep = self.post("categories/", {"society_id": self.green.pk, "name": "Upkeep"})
        self.water = self.post("categories/", {"society_id": self.green.pk, "name": "Water"})

    def post(self, path, body=None, user=None, expected=201, key=None):
        headers = {"HTTP_IDEMPOTENCY_KEY": key} if key else {}
        response = self.call(user or self.admin, "post", BASE + path, body or {}, **headers)
        return self.data(response, expected)

    def get(self, path, user=None, expected=200):
        return self.data(self.call(user or self.admin, "get", BASE + path), expected)

    def patch(self, path, body, user=None, expected=200):
        return self.data(self.call(user or self.admin, "patch", BASE + path, body), expected)

    def plan(self, expected=201, user=None, **changes):
        body = {
            "society_id": self.green.pk, "name": "Monthly", "fund_id": self.fund.pk,
            "charges": [{"category_id": self.upkeep["categoryId"], "basis": "per_flat", "rate": "1000.00"}],
            **changes,
        }
        return self.post("plans/", body, user=user, expected=expected)

    def generate(self, expected=201, month=None, **extra):
        body = {"society_id": self.green.pk, "month": f"{month or self.month:%Y-%m}", **extra}
        return self.post("bills/generate-monthly/", body, expected=expected)

    def bill(self, flat=None, amount="1000.00", expected=201, user=None, **extra):
        body = {
            "flat_id": (flat or self.flat).pk, "fund_id": self.fund.pk,
            "lines": [{"category_id": self.upkeep["categoryId"], "amount": amount}], **extra,
        }
        return self.post("bills/", body, user=user, expected=expected, key=uuid.uuid4().hex)

    def overdue_bill(self, days=10, fee_type="fixed", value="100.00", repeat="once", grace=0, flat=None) -> dict:
        bill = self.bill(flat)
        Bill.objects.filter(pk=bill["billId"]).update(
            issue_date=self.now - dt.timedelta(days=days + 15), due_date=self.now - dt.timedelta(days=days),
            late_fee_type=fee_type, late_fee_value=Decimal(value), late_fee_repeat=repeat, grace_days=grace,
        )
        return bill

    def fees(self) -> dict:
        return self.post("penalties/calculate/", {"society_id": self.green.pk}, expected=200)

    def show(self, bill, user=None, expected=200):
        return self.get(f"bills/{bill['billId']}/", user, expected)

    def pay(self, bill, amount, key="p1", user=None, expected=201, **extra):
        body = {"amount": amount, "method": "cash", **extra}
        return self.post(f"bills/{bill['billId']}/payments/", body, user=user, expected=expected, key=key)

    def adjust(self, bill, amount, kind, expected=201):
        body = {"bill_id": bill["billId"], "amount": amount, "kind": kind, "reason": "Because"}
        return self.post("adjustments/", body, expected=expected)

    def balance(self) -> Decimal:
        self.fund.refresh_from_db()
        return self.fund.balance


class SetupTests(MaintenanceTestCase):
    def test_who_may_do_what(self):
        bill = self.bill()
        for user in (self.guard, self.owner, self.nobody):
            for path in ("categories/", "plans/", "bills/", "payments/", "penalties/", "adjustments/",
                         "collection-summary/", "pending-summary/", "monthly-summary/"):
                self.get(path, user, 403)
            self.get(f"bills/{bill['billId']}/", user, 403)
            self.bill(user=user, expected=403)
            self.plan(user=user, expected=403)
            self.pay(bill, "1.00", user=user, expected=403)
            self.post("bills/generate-monthly/", {"society_id": self.green.pk, "month": "2026-01"}, user, 403)
            self.post(f"bills/{bill['billId']}/cancel/", {"reason": "x"}, user, 403)
            self.post("penalties/calculate/", {"society_id": self.green.pk}, user, 403)
        self.assertEqual(self.get("bills/", self.rwp)["totalCount"], 1)

    def test_a_collector_can_only_take_money(self):
        role = Role.objects.create(
            code="collector", name="Collector", level=Role.Level.SOCIETY, organization=self.organization
        )
        for code in ("maintenance.view", "maintenance.collect"):
            RolePermission.objects.create(role=role, permission=Permission.objects.get(code=code))
        collector = make_user("9100000008")
        make_member(collector, "collector", self.green)
        bill = self.bill()
        self.pay(bill, "10.00", user=collector)
        self.bill(user=collector, expected=403)
        self.post(f"bills/{bill['billId']}/cancel/", {"reason": "x"}, collector, 403)

    def test_another_societys_things_are_not_there(self):
        bill = self.bill()
        payment = self.pay(bill, "10.00")
        plan = self.plan()
        other_admin = make_user("9100000009")
        make_member(other_admin, Roles.society_admin, self.blue)
        for path in (f"bills/{bill['billId']}/", f"plans/{plan['planId']}/", f"payments/{payment['paymentId']}/",
                     f"bills/{bill['billId']}/receipt/", f"payments/{payment['paymentId']}/receipt/"):
            self.get(path, other_admin, 404)
        self.pay(bill, "1.00", key="x", user=other_admin, expected=404)
        self.bill(user=other_admin, expected=404)
        self.plan(user=other_admin, expected=404)
        self.post("penalties/calculate/", {"society_id": self.green.pk}, other_admin, 404)
        self.post(f"payments/{payment['paymentId']}/reverse/", {"reason": "x"}, other_admin, 404)
        self.get(f"collection-summary/?society_id={self.green.pk}", other_admin, 404)
        self.assertEqual(self.get("bills/", other_admin)["totalCount"], 0)
        # Own society, someone else's flat, fund or category in the body.
        blue_fund = Fund.objects.create(society=self.blue, name="Blue", fund_type="maintenance")
        blue_flat = make_flats(self.blue, ["1"])[0]
        self.bill(flat=blue_flat, expected=404)
        self.plan(fund_id=blue_fund.pk, name="B", expected=404)
        self.plan(name="C", applies_to="flats", flat_ids=[blue_flat.pk], expected=404)

    def test_plan_rules(self):
        self.plan(late_fee_type="fixed", expected=400)
        self.plan(late_fee_type="percent", late_fee_value="101", expected=400)
        self.plan(applies_to="flats", expected=400)
        self.plan(charges=[], expected=400)
        plan = self.plan()
        self.plan(expected=409)
        url = f"{BASE}categories/{self.upkeep['categoryId']}/"
        self.data(self.call(self.admin, "delete", url), 409)
        deleted = self.data(self.call(self.admin, "delete", f"{BASE}plans/{plan['planId']}/"))
        self.assertFalse(deleted["isActive"])
        self.data(self.call(self.admin, "delete", url))
        self.patch(f"plans/{plan['planId']}/", {"is_active": True}, expected=409)

    def test_plan_changes_are_audited(self):
        plan = self.plan()
        charges = [{"category_id": self.water["categoryId"], "basis": "per_sqft", "rate": "2.00"}]
        changed = self.patch(f"plans/{plan['planId']}/", {"charges": charges, "due_days": 7})
        self.assertEqual((changed["charges"][0]["rate"], changed["dueDays"]), ("2.00", 7))
        self.assertTrue(AuditLog.objects.filter(action="maintenance_plan_updated").exists())


class GenerationTests(MaintenanceTestCase):
    def test_amounts_are_exact_and_repeating_bills_nobody_twice(self):
        self.plan(charges=[
            {"category_id": self.upkeep["categoryId"], "basis": "per_flat", "rate": "1000.10"},
            {"category_id": self.water["categoryId"], "basis": "per_sqft", "rate": "0.01"},
        ])
        preview = self.generate(dry_run=True, expected=200)
        self.assertEqual((preview["created"], preview["total"], Bill.objects.count()), (2, "2017.22", 0))
        self.assertEqual(self.generate()["created"], 2)
        again = self.generate(expected=200)
        self.assertEqual((again["created"], again["alreadyBilled"]), (0, 2))
        bill = self.show({"billId": Bill.objects.get(flat=self.flat).pk})
        # 850.50 x 0.01 = 8.505, rounded half up.
        self.assertEqual([line["amount"] for line in bill["lines"]], ["1000.10", "8.51"])
        self.assertEqual((bill["total"], bill["amountDue"], bill["status"]), ("1008.61", "1008.61", "unpaid"))
        self.assertEqual(sorted(Bill.objects.values_list("number", flat=True)), [1, 2])
        self.assertEqual((self.balance(), LedgerEntry.objects.count()), (0, 0))

    def test_which_flats_are_billed(self):
        bare = make_flats(self.green, ["103"], flat_type="1BHK")[0]
        Flat.objects.filter(pk=self.second.pk).update(is_active=False)
        self.plan(charges=[{"category_id": self.upkeep["categoryId"], "basis": "per_sqft", "rate": "2.00"}])
        result = self.generate()
        self.assertEqual((result["created"], result["skipped"][0]["flatId"]), (1, bare.pk))
        self.plan(name="One bedroom", applies_to="flat_types", flat_types=["1BHK"])
        self.assertEqual(self.generate()["created"], 1)
        self.plan(name="Listed", applies_to="flats", flat_ids=[self.flat.pk])
        self.assertEqual(self.generate()["created"], 1)
        self.assertEqual(Bill.objects.filter(flat=self.flat).count(), 2)

    def test_daily_job_says_which_flats_it_could_not_bill(self):
        bare = make_flats(self.green, ["103"])[0]
        charges = [{"category_id": self.upkeep["categoryId"], "basis": "per_sqft", "rate": "2.00"}]
        self.plan(charges=charges, auto_generate=True, issue_day=1)
        generate_due_bills(self.green.pk)
        generate_due_bills(self.green.pk)
        told = Notification.objects.filter(event="bill_skipped")
        self.assertEqual([row.user for row in told], [self.admin])
        self.assertEqual(told[0].data["flatIds"], [bare.pk])
        self.assertIn("103", told[0].body)

    def test_only_this_month_or_next(self):
        self.plan()
        self.generate(month=add_months(self.month, -1), expected=400)
        self.generate(month=add_months(self.month, 2), expected=400)
        self.generate(month=add_months(self.month, 1))

    def test_a_cancelled_bill_is_rebuilt_by_hand_but_not_by_the_job(self):
        self.plan(issue_day=1)
        run_daily_billing()
        run_daily_billing()
        self.assertEqual(Bill.objects.count(), 2)
        bill = Bill.objects.get(flat=self.flat)
        self.post(f"bills/{bill.pk}/cancel/", {"reason": "Wrong"}, expected=200)
        self.assertEqual(generate_due_bills(self.green.pk), 0)
        kept = self.generate(expected=200)
        self.assertEqual((kept["created"], kept["cancelledEarlier"]), (0, 1))
        self.assertEqual(self.generate(rebill_cancelled=True)["created"], 1)

    def test_the_job_respects_issue_day_and_switches(self):
        plan = self.plan(issue_day=28, auto_generate=False)
        run_daily_billing()
        MaintenancePlan.objects.filter(pk=plan["planId"]).update(auto_generate=True)
        run_daily_billing()
        self.assertEqual(Bill.objects.count(), 2 if self.now.day >= 28 else 0)

    def test_a_changed_rate_leaves_old_bills_alone(self):
        plan = self.plan()
        self.generate()
        charges = [{"category_id": self.upkeep["categoryId"], "basis": "per_flat", "rate": "5.00"}]
        self.patch(f"plans/{plan['planId']}/", {"charges": charges})
        self.generate(month=add_months(self.month, 1))
        self.assertEqual(
            sorted(set(Bill.objects.values_list("charges_total", flat=True))), [Decimal("5"), Decimal("1000")]
        )

    def test_many_flats(self):
        make_flats(self.green, [f"N{i}" for i in range(2000)])
        self.plan()
        started = time.monotonic()
        self.assertEqual(self.generate()["created"], 2002)
        elapsed = time.monotonic() - started
        print(f"\n  2,002 bills generated in {elapsed:.1f}s")
        self.assertLess(elapsed, 30)


class PaymentTests(MaintenanceTestCase):
    def test_part_then_full_goes_into_the_fund(self):
        bill = self.bill()
        self.pay(bill, "400.10", key="a")
        self.assertEqual((self.show(bill)["status"], self.show(bill)["amountDue"]), ("part_paid", "599.90"))
        self.pay(bill, "599.91", key="b", expected=409)
        self.pay(bill, "599.90", key="c")
        self.assertEqual((self.show(bill)["status"], self.balance()), ("paid", Decimal("1000.00")))
        self.pay(bill, "0.01", key="d", expected=409)
        self.assertEqual(LedgerEntry.objects.filter(entry_type="bill_payment").count(), 2)
        for status, count in (("paid", 1), ("unpaid", 0)):
            self.assertEqual(self.get(f"bills/?filter_key=status&filter_value={status}")["totalCount"], count)
        call_command("check_fund_balances", stdout=StringIO())

    def test_a_repeated_key_takes_money_once(self):
        bill = self.bill()
        first = self.pay(bill, "100.00")
        self.assertEqual(self.pay(bill, "100.00", expected=200)["paymentId"], first["paymentId"])
        self.pay(bill, "101.00", expected=409)
        self.pay(bill, "100.00", key=None, expected=400)
        self.assertEqual(self.balance(), Decimal("100.00"))

    def test_bad_input(self):
        bill = self.bill()
        for amount in (100, "0", "-1", "1.005"):
            self.pay(bill, amount, expected=400)
        self.pay(bill, "1.00", method="card", expected=400)
        self.pay(bill, "1.00", paid_on="2999-01-01", expected=400)

    def test_reversal(self):
        bill = self.bill()
        payment = self.pay(bill, "1000.00")
        url = f"payments/{payment['paymentId']}/reverse/"
        entry = LedgerEntry.objects.get()
        finance = f"/api/v1/finance/ledger/{entry.pk}/reverse/"
        self.data(self.call(self.admin, "post", finance, {"reason": "x"}), 409)
        self.post(url, {"reason": "Bounced"})
        self.post(url, {"reason": "Again"}, expected=409)
        self.assertEqual((self.show(bill)["status"], self.balance()), ("unpaid", 0))
        self.pay(bill, "1000.00", key="again")

    def test_reversal_refused_when_the_money_has_left_the_fund(self):
        payment = self.pay(self.bill(), "1000.00")
        other = Fund.objects.create(society=self.green, name="Reserve", fund_type="reserve")
        body = {"from_fund_id": self.fund.pk, "to_fund_id": other.pk, "amount": "1.00", "reason": "x"}
        url = "/api/v1/finance/fund-transfers/"
        self.data(self.call(self.admin, "post", url, body, HTTP_IDEMPOTENCY_KEY="t"), 201)
        self.post(f"payments/{payment['paymentId']}/reverse/", {"reason": "Bounced"}, expected=409)
        self.assertIsNone(BillPayment.objects.get().reversed_at)

    def test_currency_is_fixed_once_there_are_bills(self):
        url = f"{SOCIETIES}{self.green.pk}/settings/"
        self.data(self.call(self.admin, "patch", url, {"currency": "USD"}))
        self.data(self.call(self.admin, "patch", url, {"currency": "INR"}))
        self.bill()
        self.data(self.call(self.admin, "patch", url, {"currency": "USD"}), 409)


class LateFeeTests(MaintenanceTestCase):
    def test_once_and_again_changes_nothing(self):
        bill = self.overdue_bill()
        self.assertEqual(self.fees()["added"], 1)
        self.assertEqual(self.fees()["added"], 0)
        shown = self.show(bill)
        self.assertEqual((shown["penaltyTotal"], shown["amountDue"], shown["isOverdue"]), ("100.00", "1100.00", True))

    def test_grace(self):
        self.overdue_bill(days=5, grace=5)
        self.assertEqual(self.fees()["added"], 0)

    def test_monthly_percent_is_on_unpaid_charges_only(self):
        bill = self.overdue_bill(days=45, fee_type="percent", value="10.00", repeat="monthly")
        self.fees()
        # No fee on a fee: both months charge 10% of the 1000.
        self.assertEqual(self.show(bill)["penaltyTotal"], "200.00")

    def test_partial_payment_lowers_the_base(self):
        bill = self.overdue_bill(fee_type="percent", value="10.00")
        self.pay(bill, "400.00", paid_on=str(self.now - dt.timedelta(days=12)))
        self.assertEqual(self.show(bill)["penaltyTotal"], "60.00")

    def test_an_earlier_payment_entered_late_removes_the_fee(self):
        bill = self.overdue_bill()
        self.fees()
        payment = self.pay(bill, "1000.00", paid_on=str(self.now - dt.timedelta(days=11)))
        shown = self.show(bill)
        self.assertEqual((shown["status"], shown["penaltyTotal"], shown["amountDue"]), ("paid", "0.00", "0.00"))
        self.assertIsNotNone(shown["penalties"][0]["removedAt"])
        # Bounced: the fee comes back.
        self.post(f"payments/{payment['paymentId']}/reverse/", {"reason": "Bounced"})
        self.assertEqual(self.show(bill)["amountDue"], "1100.00")

    def test_paying_late_still_owes_the_fee(self):
        bill = self.overdue_bill()
        self.pay(bill, "1000.00")
        shown = self.show(bill)
        self.assertEqual((shown["status"], shown["amountDue"]), ("part_paid", "100.00"))

    def test_a_fee_not_yet_added_can_be_paid_with_the_charges(self):
        bill = self.overdue_bill()
        self.pay(bill, "1100.01", key="over", expected=409)
        self.pay(bill, "1100.00")
        self.assertEqual((self.show(bill)["status"], self.show(bill)["penaltyTotal"]), ("paid", "100.00"))

    def test_money_already_taken_keeps_the_fee(self):
        bill = self.overdue_bill()
        self.fees()
        self.pay(bill, "1100.00", paid_on=str(self.now - dt.timedelta(days=11)))
        self.assertEqual((self.show(bill)["penaltyTotal"], self.show(bill)["amountDue"]), ("100.00", "0.00"))

    def test_a_later_due_date_removes_the_fee(self):
        bill = self.overdue_bill()
        self.fees()
        self.patch(f"bills/{bill['billId']}/", {"due_date": str(self.now + dt.timedelta(days=5))})
        self.assertEqual(self.show(bill)["penaltyTotal"], "0.00")
        self.patch(f"bills/{bill['billId']}/", {"charges_total": "1.00"}, expected=400)

    def test_waiver_and_adjustments(self):
        bill = self.overdue_bill()
        self.fees()
        self.adjust(bill, "-100.01", "late_fee_waiver", expected=409)
        self.adjust(bill, "-100.00", "late_fee_waiver")
        self.fees()
        self.assertEqual(self.show(bill)["amountDue"], "1000.00")
        self.adjust(bill, "-1000.01", "discount", expected=409)
        self.adjust(bill, "100.00", "discount", expected=400)
        self.adjust(bill, "50.00", "charge")
        self.assertEqual(self.show(bill)["amountDue"], "1050.00")
        self.assertEqual(self.get("adjustments/")["totalCount"], 2)
        self.assertEqual(self.get("penalties/")["totalCount"], 1)

    def test_bill_pdf_survives_line_breaks_in_typed_text(self):
        lines = [{"category_id": self.upkeep["categoryId"], "amount": "100.00", "description": "a\n" * 149 + "a"}]
        bill = self.bill(lines=lines)
        body = {"bill_id": bill["billId"], "amount": "1.00", "kind": "charge", "reason": "b\n" * 29 + "b"}
        self.post("adjustments/", body)
        response = self.call(self.admin, "get", f"{BASE}bills/{bill['billId']}/receipt/")
        self.assertEqual(response.status_code, 200)

    def test_fully_waived_bill_is_paid(self):
        bill = self.bill()
        self.assertEqual(self.adjust(bill, "-1000.00", "discount")["status"], "paid")


class CancelTests(MaintenanceTestCase):
    def test_cancel(self):
        bill = self.bill()
        payment = self.pay(bill, "10.00")
        cancel = f"bills/{bill['billId']}/cancel/"
        self.post(cancel, {"reason": "Wrong flat"}, expected=409)
        self.post(f"payments/{payment['paymentId']}/reverse/", {"reason": "Wrong"})
        data = self.post(cancel, {"reason": "Wrong flat"}, expected=200)
        self.assertEqual((data["status"], data["amountDue"]), ("cancelled", "0.00"))
        self.post(cancel, {"reason": "Again"}, expected=409)
        self.pay(bill, "1.00", key="z", expected=409)
        self.adjust(bill, "1.00", "charge", expected=409)


class ResidentTests(MaintenanceTestCase):
    def occupy(self, phone, relation, start_months_ago=0, sponsor=None, can_pay=False, flat=None):
        user = make_user(phone)
        resident = Resident.objects.create(society=self.green, user=user)
        make_member(user, Roles.family_member if sponsor else relation, self.green)
        occupancy = Occupancy.objects.create(
            society=self.green, resident=resident, flat=flat or self.flat, relation=relation, sponsor=sponsor,
            start_date=add_months(self.month, -start_months_ago), can_pay_bills=can_pay,
            entered_name="Someone", entered_contact=phone,
        )
        return user, occupancy

    def seen(self, user) -> list:
        return sorted(row["billId"] for row in self.get("my-bills/", user)["data"])

    def test_who_sees_which_bills(self):
        old = self.bill(period=str(add_months(self.month, -3)))["billId"]
        new = self.bill()["billId"]
        self.bill(flat=self.second)
        landlord, _ = self.occupy("9200000001", "owner", 12)
        tenant, tenancy = self.occupy("9200000002", "tenant", 1)
        payer, _ = self.occupy("9200000003", "family", 1, sponsor=tenancy, can_pay=True)
        child, _ = self.occupy("9200000004", "family", 1, sponsor=tenancy)
        self.assertEqual(self.seen(landlord), [old, new])
        self.assertEqual(self.seen(tenant), [new])
        self.assertEqual(self.seen(payer), [new])
        self.get("my-bills/", child, 403)
        self.get("my-dues/", self.nobody, 403)
        self.assertEqual(self.get("my-dues/", tenant)["totals"], [{"currency": "INR", "amountDue": "1000.00"}])

        receipt = f"{BASE}bills/{new}/receipt/"
        response = self.call(tenant, "get", receipt)
        self.assertEqual((response.status_code, response["Content-Type"]), (200, "application/pdf"))
        self.assertTrue(response.content.startswith(b"%PDF"))
        self.get(f"bills/{old}/receipt/", tenant, 404)
        self.get(f"bills/{new}/receipt/", child, 404)
        payment = self.pay({"billId": new}, "5.00", reference="<b>not markup & safe")
        response = self.call(payer, "get", f"{BASE}payments/{payment['paymentId']}/receipt/")
        self.assertTrue(response.content.startswith(b"%PDF"))
        self.get(f"payments/{payment['paymentId']}/receipt/", child, 404)
        self.assertTrue(self.call(self.admin, "get", receipt).content.startswith(b"%PDF"))

        Occupancy.objects.filter(pk=tenancy.pk).update(end_date=self.now)
        self.get("my-bills/", tenant, 403)
        self.get("my-bills/", payer, 403)
        self.get(f"bills/{new}/receipt/", tenant, 404)


class SummaryTests(MaintenanceTestCase):
    def test_totals(self):
        first = self.overdue_bill()
        second = self.bill(flat=self.second)
        cancelled = self.bill(amount="9.00")
        self.post(f"bills/{cancelled['billId']}/cancel/", {"reason": "x"}, expected=200)
        self.pay(first, "300.00", key="a")
        self.pay(second, "200.00", key="b", method="upi")
        reversed_payment = self.pay(second, "1.00", key="c")
        self.post(f"payments/{reversed_payment['paymentId']}/reverse/", {"reason": "x"})
        self.assertEqual(self.get("collection-summary/")["totals"], [{"currency": "INR", "collected": "500.00"}])
        pending = self.get("pending-summary/")["totals"][0]
        self.assertEqual((pending["pending"], pending["overdue"]), ("1600.00", "800.00"))
        month = self.get(f"monthly-summary/?society_id={self.green.pk}")["rows"][0]
        self.assertEqual((month["billed"], month["collected"], month["bills"]), ("2100.00", "500.00", 2))


class ConcurrencyTests(TransactionTestCase):
    serialized_rollback = True

    def setUp(self):
        self.society = make_society("RWP", "RACE")
        self.admin = make_user("9300000001")
        make_member(self.admin, Roles.society_admin, self.society)
        self.flats = make_flats(self.society, ["1", "2", "3"])
        self.fund = Fund.objects.create(society=self.society, name="M", fund_type="maintenance")
        self.category = self.post("categories/", {"society_id": self.society.pk, "name": "Upkeep"})[1]
        self.post("plans/", {
            "society_id": self.society.pk, "name": "P", "fund_id": self.fund.pk,
            "charges": [{"category_id": self.category["categoryId"], "basis": "per_flat", "rate": "100.00"}],
        })

    def post(self, path, body, **headers):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token_for(self.admin)}")
        response = client.post(BASE + path, body, format="json", **headers)
        return response.status_code, response.json().get("data")

    def together(self, *calls) -> list:
        barrier, results = threading.Barrier(len(calls)), [None] * len(calls)

        def run(index, call):
            barrier.wait()
            try:
                results[index] = call()[0]
            finally:
                connection.close()

        threads = [threading.Thread(target=run, args=item) for item in enumerate(calls)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)
        return results

    def month(self, offset=0) -> str:
        return f"{add_months(month_start(today(self.society)), offset):%Y-%m}"

    def generate(self, offset=0):
        return self.post("bills/generate-monthly/", {"society_id": self.society.pk, "month": self.month(offset)})

    def pay(self, bill_id, key):
        body = {"amount": "100.00", "method": "cash"}
        return self.post(f"bills/{bill_id}/payments/", body, HTTP_IDEMPOTENCY_KEY=key)

    def test_parallel_generation_and_payments(self):
        self.assertEqual(sorted(self.together(self.generate, self.generate)), [200, 201])
        self.assertEqual(Bill.objects.count(), 3)
        first, second, third = Bill.objects.order_by("pk").values_list("pk", flat=True)
        self.assertEqual(sorted(self.together(lambda: self.pay(first, "a"), lambda: self.pay(first, "b"))), [201, 409])
        self.assertEqual(sorted(self.together(lambda: self.pay(second, "c"), lambda: self.pay(second, "c"))), [200, 201])
        # Payments hold the fund while generation holds the society: neither may wait on the other forever.
        for offset in (1,):
            results = self.together(lambda: self.generate(offset), lambda: self.pay(third, "d"))
            self.assertEqual(results, [201, 201])
        self.fund.refresh_from_db()
        self.assertEqual(self.fund.balance, Decimal("300.00"))
        call_command("check_fund_balances", stdout=StringIO())
