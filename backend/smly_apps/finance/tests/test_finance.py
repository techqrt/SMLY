import threading
from decimal import Decimal
from io import StringIO

from django.core.management import CommandError, call_command
from django.db import DatabaseError, connection, transaction
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from smly.constants import Roles
from smly_apps.access.models import Permission, Role, RolePermission
from smly_apps.audit.models import AuditLog
from smly_apps.common.tenancy import build_scope
from smly_apps.finance.dataclasses.request import TransferRequest
from smly_apps.finance.models import Fund, FundTransfer, LedgerEntry
from smly_apps.finance.views.transfer import TransferView
from smly_apps.organizations.tests.base import SOCIETIES, SUPER, OrganizationTestCase
from smly_apps.testsupport.factories import access_token_for, make_member, make_society, make_user

FINANCE = "/api/v1/finance/"


class FinanceTestCase(OrganizationTestCase):
    def setUp(self):
        super().setUp()
        self.upkeep = self.fund("Maintenance", "1000.00")
        self.reserve = self.fund("Reserve")

    def fund(self, name: str, opening: str | None = None, society=None, user=None, expected: int = 201):
        body = {"society_id": (society or self.green).pk, "name": name, "fund_type": "maintenance"}
        if opening:
            body["opening_balance"] = opening
        return self.data(self.call(user or self.admin, "post", f"{FINANCE}funds/", body), expected)

    def post(self, path: str, body: dict, user=None, expected: int = 201):
        return self.data(self.call(user or self.admin, "post", FINANCE + path, body), expected)

    def get(self, path: str, user=None, expected: int = 200):
        return self.data(self.call(user or self.admin, "get", FINANCE + path), expected)

    def transfer(self, amount, key: str = "k1", source=None, target=None, user=None, expected: int = 201, **extra):
        body = {
            "from_fund_id": (source or self.upkeep)["fundId"],
            "to_fund_id": (target or self.reserve)["fundId"],
            "amount": amount,
            "reason": "Moving",
            **extra,
        }
        headers = {"HTTP_IDEMPOTENCY_KEY": key} if key else {}
        response = self.call(user or self.admin, "post", f"{FINANCE}fund-transfers/", body, **headers)
        return self.data(response, expected)

    def balance(self, fund: dict) -> str:
        return self.get(f"funds/{fund['fundId']}/", self.rwp)["balance"]


class FundTests(FinanceTestCase):
    def test_money_is_exact_and_sent_as_text(self):
        self.assertEqual((self.upkeep["balance"], self.reserve["balance"]), ("1000.00", "0.00"))
        for amount in ("0.10", "0.10", "0.10"):
            self.transfer(amount, key=amount + str(LedgerEntry.objects.count()))
        self.assertEqual((self.balance(self.upkeep), self.balance(self.reserve)), ("999.70", "0.30"))

    def test_amounts_must_be_positive_text(self):
        for amount in (10, 10.5, "0", "-1", "1.005", "abc", "10000000000000"):
            with self.subTest(amount=amount):
                self.transfer(amount, expected=400)

    def test_who_may_do_what(self):
        for user in (self.guard, self.owner, self.nobody):
            self.fund("New", user=user, expected=403)
            self.get("funds/", user, 403)
            self.get("ledger/", user, 403)
            self.transfer("1.00", user=user, expected=403)
        self.assertEqual(self.get("funds/", self.rwp)["totalCount"], 2)

    def test_a_custom_role_gets_only_what_it_is_granted(self):
        role = Role.objects.create(
            code="auditor", name="Auditor", level=Role.Level.SOCIETY, organization=self.organization
        )
        RolePermission.objects.create(role=role, permission=Permission.objects.get(code="finance.view"))
        auditor = make_user("9100000008")
        make_member(auditor, "auditor", self.green)
        self.get("funds/", auditor)
        self.fund("New", user=auditor, expected=403)
        self.transfer("1.00", user=auditor, expected=403)

    def test_names_and_deactivation(self):
        self.fund("maintenance", expected=409)
        url = f"{FINANCE}funds/{self.upkeep['fundId']}/"
        self.data(self.call(self.admin, "patch", url, {"is_active": False}), 409)
        self.data(self.call(self.admin, "patch", url, {"balance": "5.00"}), 400)
        empty = f"{FINANCE}funds/{self.reserve['fundId']}/"
        self.data(self.call(self.admin, "patch", empty, {"is_active": False}))
        self.transfer("1.00", expected=409)
        self.assertEqual(self.balance(self.upkeep), "1000.00")

    def test_one_live_opening_balance(self):
        path = f"funds/{self.upkeep['fundId']}/opening-balance/"
        self.post(path, {"amount": "5.00"}, expected=409)
        entry = self.get("ledger/")["data"][0]
        self.post(f"ledger/{entry['entryId']}/reverse/", {"reason": "Wrong figure"})
        self.assertEqual(self.post(path, {"amount": "900.00"})["balanceAfter"], "900.00")

    def test_dates(self):
        self.transfer("1.00", expected=400, transfer_date="2999-01-01")
        self.post(f"funds/{self.reserve['fundId']}/opening-balance/",
                  {"amount": "1.00", "entry_date": "2999-01-01"}, expected=400)


class TransferTests(FinanceTestCase):
    def test_both_sides_are_recorded(self):
        data = self.transfer("250.00")
        self.assertEqual([e["amount"] for e in data["entries"]], ["-250.00", "250.00"])
        self.assertEqual([e["balanceAfter"] for e in data["entries"]], ["750.00", "250.00"])
        history = self.get(f"funds/{self.reserve['fundId']}/transactions/")
        self.assertEqual(history["totalCount"], 1)
        self.assertEqual(self.get("ledger/?filter_key=entryType&filter_value=transfer")["totalCount"], 2)
        self.assertTrue(AuditLog.objects.filter(action="funds_transferred").exists())

    def test_overdraw_changes_nothing(self):
        self.transfer("1000.01", expected=409)
        self.assertEqual((self.balance(self.upkeep), FundTransfer.objects.count()), ("1000.00", 0))

    def test_repeating_a_key_moves_money_once(self):
        first = self.transfer("100.00")
        again = self.transfer("100.00", expected=200)
        self.assertEqual(again["transferId"], first["transferId"])
        self.transfer("101.00", expected=409)
        self.transfer("1.00", key="", expected=400)
        self.assertEqual(self.balance(self.upkeep), "900.00")

    def test_funds_of_another_society(self):
        blue = self.fund("Blue fund", "50.00", self.blue, self.rwp)
        self.transfer("1.00", target=blue, expected=404)
        self.transfer("1.00", target=blue, user=self.rwp, expected=404)
        self.get(f"funds/{blue['fundId']}/", expected=404)
        self.get(f"funds/{blue['fundId']}/transactions/", expected=404)
        self.fund("Sneaky", society=self.blue, expected=404)
        self.post(f"funds/{blue['fundId']}/opening-balance/", {"amount": "1.00"}, expected=404)
        entry = LedgerEntry.objects.get(fund_id=blue["fundId"])
        self.get(f"ledger/{entry.pk}/", expected=404)
        self.post(f"ledger/{entry.pk}/reverse/", {"reason": "x"}, expected=404)


class ReversalTests(FinanceTestCase):
    def test_a_transfer_is_reversed_on_both_sides_once(self):
        entries = self.transfer("100.00")["entries"]
        made = self.post(f"ledger/{entries[1]['entryId']}/reverse/", {"reason": "Mistake"})
        self.assertEqual([e["amount"] for e in made], ["100.00", "-100.00"])
        self.assertEqual((self.balance(self.upkeep), self.balance(self.reserve)), ("1000.00", "0.00"))
        for entry in entries:
            self.post(f"ledger/{entry['entryId']}/reverse/", {"reason": "Again"}, expected=409)
        self.post(f"ledger/{made[0]['entryId']}/reverse/", {"reason": "Undo"}, expected=409)

    def test_a_reversal_cannot_overdraw(self):
        first = self.transfer("100.00")["entries"]
        self.transfer("100.00", key="k2", source=self.reserve, target=self.upkeep)
        self.post(f"ledger/{first[0]['entryId']}/reverse/", {"reason": "Late"}, expected=409)
        self.assertEqual(LedgerEntry.objects.filter(entry_type="reversal").count(), 0)
        self.assertEqual(self.balance(self.upkeep), "1000.00")


class LedgerIntegrityTests(FinanceTestCase):
    def test_the_database_refuses_changes(self):
        entry = LedgerEntry.objects.get()
        for change in (
            lambda: LedgerEntry.objects.filter(pk=entry.pk).update(amount=Decimal("1")),
            lambda: entry.delete(),
        ):
            with self.assertRaises(DatabaseError), transaction.atomic():
                change()
        with self.assertRaises(DatabaseError), transaction.atomic():
            Fund.objects.filter(pk=self.upkeep["fundId"]).update(balance=Decimal("-1"))

    def test_the_check_command(self):
        self.transfer("10.00")
        call_command("check_fund_balances", stdout=StringIO())
        Fund.objects.filter(pk=self.upkeep["fundId"]).update(balance=Decimal("1.00"))
        with self.assertRaises(CommandError):
            call_command("check_fund_balances", stderr=StringIO())


class CurrencyTests(FinanceTestCase):
    def test_currency_is_fixed_once_money_is_recorded(self):
        url = f"{SOCIETIES}{self.green.pk}/settings/"
        self.data(self.call(self.admin, "patch", url, {"currency": "USD"}), 409)
        self.data(self.call(self.admin, "patch", url, {"currency": "INR"}))
        self.data(self.call(self.admin, "patch", url, {"timezone": "Asia/Dubai"}))
        self.data(self.call(self.rwp, "patch", f"{SOCIETIES}{self.blue.pk}/settings/", {"currency": "USD"}))

    def test_the_organization_default_is_fixed_too(self):
        url = f"{SUPER}settings/"
        self.data(self.call(self.rwp, "patch", url, {"currency": "USD"}), 409)


class ParallelTransferTests(TransactionTestCase):
    serialized_rollback = True

    def setUp(self):
        society = make_society("RWP", "GREEN")
        self.admin = make_user("9100000002")
        make_member(self.admin, Roles.society_admin, society)
        self.first, self.second = (
            Fund.objects.create(society=society, name=name, fund_type="other", balance=Decimal("100.00"))
            for name in ("A", "B")
        )

    def run_together(self, *moves) -> list:
        results, barrier = [], threading.Barrier(len(moves))

        def move(number, source, target, amount):
            try:
                scope = build_scope(self.admin)
                barrier.wait()
                request = TransferRequest(source.pk, target.pk, Decimal(amount), "Parallel")
                TransferView().create_extract(request, f"key-{number}", scope, self.admin)
                results.append("moved")
            except Exception as error:
                results.append(type(error).__name__)
            finally:
                connection.close()

        threads = [threading.Thread(target=move, args=(n, *args)) for n, args in enumerate(moves)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        return sorted(results)

    def balances(self) -> list:
        return list(Fund.objects.order_by("name").values_list("balance", flat=True))

    def test_a_fund_cannot_be_spent_twice(self):
        results = self.run_together((self.first, self.second, "80.00"), (self.first, self.second, "80.00"))
        self.assertEqual(results, ["Conflict", "moved"])
        self.assertEqual(self.balances(), [Decimal("20.00"), Decimal("180.00")])

    def test_opposite_transfers_do_not_deadlock(self):
        results = self.run_together((self.first, self.second, "10.00"), (self.second, self.first, "30.00"))
        self.assertEqual(results, ["moved", "moved"])
        self.assertEqual(self.balances(), [Decimal("120.00"), Decimal("80.00")])
