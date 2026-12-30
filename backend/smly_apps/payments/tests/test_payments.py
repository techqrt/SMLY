import datetime as dt
import json
import threading
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.db import connection
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from smly.constants import Roles
from smly_apps.audit.models import AuditLog
from smly_apps.finance.models import Expense, Fund, LedgerEntry
from smly_apps.maintenance.models import Bill, BillPayment
from smly_apps.maintenance.tests.test_maintenance import BASE, MaintenanceTestCase, make_flats
from smly_apps.payments.gateway import signature
from smly_apps.payments.models import GatewayAccount, GatewayTransaction, Refund, WebhookEvent
from smly_apps.payments.tasks import reconcile_daily, recheck_open_payments
from smly_apps.residents.models import Occupancy, Resident
from smly_apps.testsupport.factories import access_token_for, make_member, make_society, make_user
from smly_apps.testsupport.gateway import FakeGateway

PAY = "/api/v1/payments/"
RECON = "/api/v1/finance/reconciliation/"
KEY_SECRET, HOOK_SECRET = "key-secret-123456", "hook-secret-123456"


def make_resident(society, flat, phone, relation="owner"):
    user = make_user(phone)
    resident = Resident.objects.create(society=society, user=user)
    make_member(user, relation, society)
    Occupancy.objects.create(
        society=society, resident=resident, flat=flat, relation=relation, start_date=dt.date(2020, 1, 1),
        entered_name="R", entered_contact=phone,
    )
    return user


class PaymentTestCase(MaintenanceTestCase):
    def setUp(self):
        super().setUp()
        FakeGateway.reset()
        self.resident = make_resident(self.green, self.flat, "9400000001")
        self.account = self.save_account()
        self.bill_row = self.bill()

    def api(self, user, method, path, body=None, expected=200, **headers):
        return self.data(self.call(user, method, PAY + path, body, **headers), expected)

    def save_account(self, expected=200, user=None, **changes):
        body = {
            "society_id": self.green.pk, "key_id": "rzp_test_abc", "key_secret": KEY_SECRET,
            "webhook_secret": HOOK_SECRET, "confirm": True, **changes,
        }
        return self.api(user or self.rwp, "put", "account/", body, expected)

    def initiate(self, bill=None, user=None, expected=201):
        return self.api(user or self.resident, "post", "initiate/", {"bill_id": (bill or self.bill_row)["billId"]},
                        expected)

    def verify(self, order, payment, user=None, expected=200, sig=None):
        message = f"{order['orderId']}|{payment['id']}".encode()
        body = {
            "transaction_id": order["transactionId"], "razorpay_payment_id": payment["id"],
            "razorpay_signature": sig or signature(KEY_SECRET, message),
        }
        return self.api(user or self.resident, "post", "verify/", body, expected)

    def paid(self, bill=None) -> dict:
        order = self.initiate(bill)
        self.verify(order, FakeGateway.pay(order["orderId"]))
        return order

    def hook(self, name, event_id="e1", secret=HOOK_SECRET, expected=200, **entities):
        body = json.dumps(
            {"event": name, "payload": {key: {"entity": value} for key, value in entities.items()}}
        ).encode()
        response = APIClient().post(
            self.account["webhookPath"], data=body, content_type="application/json",
            HTTP_X_RAZORPAY_SIGNATURE=signature(secret, body), HTTP_X_RAZORPAY_EVENT_ID=event_id,
        )
        self.assertEqual(response.status_code, expected, response.content)

    def refund(self, order, amount=None, key="r1", expected=201, user=None):
        body = {"transaction_id": order["transactionId"], "reason": "Asked"}
        if amount:
            body["amount"] = amount
        headers = {"HTTP_IDEMPOTENCY_KEY": key} if key else {}
        return self.api(user or self.admin, "post", "refunds/", body, expected, **headers)

    def cash(self, amount, key="c1", bill=None):
        return self.pay(bill or self.bill_row, amount, key=key)

    def state(self, bill=None) -> tuple:
        shown = self.show(bill or self.bill_row)
        return shown["status"], shown["amountDue"]


class AccountTests(PaymentTestCase):
    def test_only_rwp_sets_keys_and_secrets_never_come_out(self):
        for user in (self.admin, self.resident, self.guard):
            self.save_account(user=user, expected=403)
            self.api(user, "get", f"account/?society_id={self.green.pk}", expected=403)
        shown = self.api(self.rwp, "get", f"account/?society_id={self.green.pk}")
        stored = GatewayAccount.objects.get()
        everything = json.dumps([shown, self.account, list(AuditLog.objects.values("old_values", "new_values"))])
        for secret in (KEY_SECRET, HOOK_SECRET, stored.key_secret, stored.webhook_secret):
            self.assertNotIn(secret, everything)
        self.assertNotIn(KEY_SECRET, stored.key_secret)

    def test_first_save_needs_both_secrets_and_later_ones_keep_them(self):
        self.save_account(society_id=self.blue.pk, key_secret="", webhook_secret="", expected=400)
        before = GatewayAccount.objects.get().key_secret
        self.save_account(key_secret="", webhook_secret="")
        self.assertEqual(GatewayAccount.objects.get().key_secret, before)

    def test_old_webhook_secret_still_works_for_a_day(self):
        order = self.initiate()
        payment = FakeGateway.pay(order["orderId"])
        self.save_account(webhook_secret="a-new-hook-secret")
        self.hook("payment.captured", payment=payment)
        self.assertEqual(self.state(), ("paid", "0.00"))


class CashStillWorksTests(MaintenanceTestCase):
    def test_a_society_without_razorpay_takes_cash(self):
        resident = make_resident(self.green, self.flat, "9400000001")
        bill = self.bill()
        self.data(self.call(resident, "post", f"{PAY}initiate/", {"bill_id": bill["billId"]}), 503)
        self.pay(bill, "400.00", key="a")
        self.pay(bill, "600.00", key="b")
        self.assertEqual(self.show(bill)["status"], "paid")
        self.pay(bill, "1.00", key="c", method="online", expected=400)


class CheckoutTests(PaymentTestCase):
    def test_no_order_for_a_deactivated_fund(self):
        Fund.objects.filter(pk__in=Bill.objects.filter(pk=self.bill_row["billId"]).values("fund_id")).update(
            is_active=False
        )
        self.initiate(expected=409)

    def test_the_server_sets_the_full_amount(self):
        order = self.initiate()
        self.assertEqual((order["amount"], order["amountPaise"], order["keyId"]), ("1000.00", 100000, "rzp_test_abc"))
        self.assertEqual(self.initiate(expected=200)["orderId"], order["orderId"])
        body = {"bill_id": self.bill_row["billId"], "amount": "1.00"}
        self.api(self.resident, "post", "initiate/", body, 400)

    def test_a_late_fee_is_part_of_the_amount(self):
        bill = self.overdue_bill()
        self.assertEqual(self.initiate(bill)["amount"], "1100.00")

    def test_who_may_start_a_payment(self):
        for user in (self.admin, self.nobody, self.owner):
            self.initiate(user=user, expected=404 if user != self.nobody else 403)
        self.initiate(self.bill(flat=self.second), expected=404)

    def test_refusals(self):
        self.cash("999.50")
        self.initiate(expected=409)
        self.cash("0.50", key="c2")
        self.initiate(expected=409)

    def test_no_answer_from_razorpay(self):
        FakeGateway.fail = {"create_order": "unavailable"}
        self.initiate(expected=502)
        self.assertEqual(GatewayTransaction.objects.get().status, "failed")
        FakeGateway.fail = {}
        self.initiate()

    def test_verify_records_once(self):
        order = self.initiate()
        payment = FakeGateway.pay(order["orderId"])
        self.assertEqual(self.verify(order, payment)["status"], "paid")
        self.assertEqual(self.verify(order, payment)["status"], "paid")
        self.assertEqual(self.state(), ("paid", "0.00"))
        self.fund.refresh_from_db()
        self.assertEqual((self.fund.balance, BillPayment.objects.count()), (Decimal("1000.00"), 1))
        record = BillPayment.objects.get()
        self.assertEqual((record.method, record.received_by, record.reference), ("online", None, payment["id"]))
        self.post(f"payments/{record.pk}/reverse/", {"reason": "x"}, expected=409)
        call_command("check_fund_balances", stdout=StringIO())

    def test_verify_trusts_nothing_from_the_browser(self):
        order = self.initiate()
        payment = FakeGateway.pay(order["orderId"])
        self.verify(order, payment, sig="0" * 64, expected=400)
        other = make_resident(self.green, self.second, "9400000002")
        self.verify(order, payment, user=other, expected=404)
        self.assertEqual(LedgerEntry.objects.count(), 0)

    def test_only_captured_money_counts(self):
        order = self.initiate()
        payment = FakeGateway.pay(order["orderId"], status="authorized")
        self.assertEqual(self.verify(order, payment)["status"], "created")
        self.assertEqual(self.state(), ("unpaid", "1000.00"))
        FakeGateway.fail = {"fetch_payment": "unavailable"}
        self.assertEqual(self.verify(order, payment)["status"], "created")

    def test_own_history_and_receipt(self):
        order = self.paid()
        mine = self.api(self.resident, "get", "my-transactions/")
        self.assertEqual(mine["totalCount"], 1)
        url = f"{PAY}transactions/{order['transactionId']}/receipt/"
        for user in (self.resident, self.admin):
            self.assertTrue(self.call(user, "get", url).content.startswith(b"%PDF"))
        other = make_resident(self.green, self.second, "9400000002")
        self.data(self.call(other, "get", url), 404)


class WebhookTests(PaymentTestCase):
    def test_signature_and_address(self):
        order = self.initiate()
        payment = FakeGateway.pay(order["orderId"])
        self.hook("payment.captured", secret="wrong-secret", expected=400, payment=payment)
        self.assertEqual((WebhookEvent.objects.count(), LedgerEntry.objects.count()), (0, 0))
        response = APIClient().post(f"{PAY}webhook/razorpay/nope/", data=b"{}", content_type="application/json")
        self.assertEqual(response.status_code, 404)

    def test_repeats_and_order_of_arrival(self):
        order = self.initiate()
        failed = FakeGateway.pay(order["orderId"], status="failed")
        payment = FakeGateway.pay(order["orderId"])
        self.hook("payment.failed", "e1", payment=failed)
        self.hook("payment.captured", "e2", payment=payment)
        self.hook("payment.captured", "e2", payment=payment)
        self.hook("order.paid", "e3", payment=payment)
        self.hook("payment.failed", "e4", payment=failed)
        self.verify(order, payment)
        self.assertEqual((self.state(), LedgerEntry.objects.count()), (("paid", "0.00"), 1))
        self.assertEqual(GatewayTransaction.objects.get().status, "paid")

    def test_unknown_things_are_acknowledged(self):
        self.hook("payment.captured", payment={"id": "pay_x", "order_id": "order_x"})
        self.hook("something.else", "e2")
        self.hook("payment.captured", "e3", payment={})
        self.assertEqual(LedgerEntry.objects.count(), 0)

    def test_dispute_is_flagged(self):
        self.paid()
        payment_id = GatewayTransaction.objects.get().payment_id
        self.hook("payment.dispute.created", dispute={"id": "disp_1", "payment_id": payment_id})
        self.assertEqual(GatewayTransaction.objects.get().issue, "Dispute created")


class UnappliedTests(PaymentTestCase):
    def held(self, order) -> dict:
        row = self.api(self.admin, "get", f"transactions/{order['transactionId']}/")
        self.assertEqual(row["status"], "unapplied")
        return row

    def test_paid_in_cash_meanwhile(self):
        order = self.initiate()
        self.cash("500.00")
        self.verify(order, FakeGateway.pay(order["orderId"]))
        self.assertEqual(self.held(order)["unappliedAmount"], "1000.00")
        self.assertEqual((self.state(), LedgerEntry.objects.count()), (("part_paid", "500.00"), 1))

    def test_bill_cancelled_meanwhile(self):
        order = self.initiate()
        self.post(f"bills/{self.bill_row['billId']}/cancel/", {"reason": "x"}, expected=200)
        self.verify(order, FakeGateway.pay(order["orderId"]))
        self.assertEqual(self.held(order)["issue"], "The bill was cancelled")
        # Returning it moves nothing in the ledger.
        self.refund(order)
        self.assertEqual((LedgerEntry.objects.count(), Refund.objects.get().from_unapplied), (0, True))
        self.refund(order, key="r2", expected=409)

    def test_a_second_payment_of_one_order(self):
        order = self.paid()
        self.hook("payment.captured", payment=FakeGateway.pay(order["orderId"]))
        statuses = sorted(GatewayTransaction.objects.values_list("status", flat=True))
        self.assertEqual((statuses, LedgerEntry.objects.count()), (["paid", "unapplied"], 1))

    def test_a_fee_added_while_paying_stays_due(self):
        order = self.initiate()
        Bill.objects.filter(pk=self.bill_row["billId"]).update(
            due_date=self.now - dt.timedelta(days=5), late_fee_type="fixed", late_fee_value=Decimal("100")
        )
        self.verify(order, FakeGateway.pay(order["orderId"]))
        self.assertEqual(self.state(), ("part_paid", "100.00"))


class RefundTests(PaymentTestCase):
    def test_part_refund_makes_the_bill_due_again(self):
        order = self.paid()
        data = self.refund(order, "300.00")
        self.assertEqual((data["status"], data["amount"]), ("pending", "300.00"))
        self.assertEqual(self.state(), ("part_paid", "300.00"))
        self.fund.refresh_from_db()
        self.assertEqual(self.fund.balance, Decimal("700.00"))
        self.assertEqual(self.refund(order, "300.00")["refundId"], data["refundId"])
        self.refund(order, "301.00", expected=409)
        self.refund(order, "700.01", key="r2", expected=409)
        self.refund(order, "0.50", key="r3", expected=400)
        self.refund(order, key=None, expected=400)
        self.assertEqual(len(FakeGateway.refunds), 1)
        totals = self.get("collection-summary/")["totals"][0]
        self.assertEqual(totals["collected"], "700.00")
        call_command("check_fund_balances", stdout=StringIO())

    def test_who_may_refund(self):
        order = self.paid()
        for user in (self.resident, self.guard, self.owner):
            self.refund(order, user=user, expected=403)
            self.api(user, "get", "transactions/", expected=403)
            self.api(user, "get", "refunds/", expected=403)
        other = make_user("9100000009")
        make_member(other, Roles.society_admin, self.blue)
        self.refund(order, user=other, expected=404)
        self.api(other, "get", f"transactions/{order['transactionId']}/", expected=404)
        self.assertEqual(self.api(other, "get", "transactions/")["totalCount"], 0)

    def test_no_money_in_the_fund_no_refund(self):
        order = self.paid()
        other = Fund.objects.create(society=self.green, name="Reserve", fund_type="reserve")
        body = {"from_fund_id": self.fund.pk, "to_fund_id": other.pk, "amount": "1000.00", "reason": "x"}
        url = "/api/v1/finance/fund-transfers/"
        self.data(self.call(self.admin, "post", url, body, HTTP_IDEMPOTENCY_KEY="t"), 201)
        self.refund(order, expected=409)
        self.assertEqual((Refund.objects.count(), FakeGateway.refunds), (0, {}))

    def test_failed_and_refused_refunds_put_the_money_back(self):
        order = self.paid()
        FakeGateway.fail = {"create_refund": "rejected"}
        self.assertEqual(self.refund(order)["status"], "failed")
        self.assertEqual(self.state(), ("paid", "0.00"))
        FakeGateway.fail = {}
        self.refund(order, key="r2")
        sent = next(iter(FakeGateway.refunds.values()))
        self.hook("refund.failed", refund=sent)
        self.hook("refund.failed", "e2", refund=sent)
        self.assertEqual(self.state(), ("paid", "0.00"))
        call_command("check_fund_balances", stdout=StringIO())

    def test_failed_after_the_bill_was_paid_again(self):
        order = self.paid()
        self.refund(order)
        self.cash("1000.00")
        self.hook("refund.failed", refund=next(iter(FakeGateway.refunds.values())))
        row = GatewayTransaction.objects.get()
        self.assertEqual((row.unapplied_amount, self.state()), (Decimal("1000.00"), ("paid", "0.00")))
        self.refund(order, key="r2")
        self.assertTrue(Refund.objects.latest("pk").from_unapplied)

    def test_no_answer_is_asked_again_with_the_same_key(self):
        order = self.paid()
        FakeGateway.fail = {"create_refund": "unavailable"}
        self.assertEqual(self.refund(order)["status"], "pending")
        FakeGateway.fail = {}
        recheck_open_payments()
        recheck_open_payments()
        self.assertEqual(len(FakeGateway.refunds), 1)
        next(iter(FakeGateway.refunds.values()))["status"] = "processed"
        recheck_open_payments()
        self.assertEqual(Refund.objects.get().status, "processed")

    def test_lost_answer_matched_and_outside_refund_flagged(self):
        order = self.paid()
        payment_id = GatewayTransaction.objects.get().payment_id
        FakeGateway.fail = {"create_refund": "unavailable"}
        self.refund(order, "100.00")
        refund = Refund.objects.get()
        entity = {"id": "rfnd_a", "payment_id": payment_id, "notes": {"smly_refund": str(refund.pk)}}
        self.hook("refund.processed", refund=entity)
        refund.refresh_from_db()
        self.assertEqual((refund.status, refund.refund_id), ("processed", "rfnd_a"))
        self.hook("refund.processed", "e2", refund={"id": "rfnd_b", "payment_id": payment_id, "notes": []})
        self.assertIn("outside SMLY", GatewayTransaction.objects.get().issue)

    def test_a_refund_brings_no_late_fee_for_the_time_it_was_paid(self):
        bill = self.overdue_bill()
        Bill.objects.filter(pk=bill["billId"]).update(due_date=self.now + dt.timedelta(days=1))
        order = self.paid(bill)
        Bill.objects.filter(pk=bill["billId"]).update(due_date=self.now - dt.timedelta(days=10))
        BillPayment.objects.update(paid_on=self.now - dt.timedelta(days=12))
        self.refund(order)
        self.assertEqual(self.show(bill)["penaltyTotal"], "0.00")

    def test_bill_can_be_cancelled_after_a_full_refund(self):
        order = self.paid()
        cancel = f"bills/{self.bill_row['billId']}/cancel/"
        self.post(cancel, {"reason": "x"}, expected=409)
        self.refund(order)
        self.post(cancel, {"reason": "x"}, expected=200)


class ReconciliationTests(PaymentTestCase):
    def item(self, payment) -> dict:
        return {
            "type": "payment", "entity_id": payment["id"], "order_id": payment["order_id"],
            "amount": payment["amount"], "fee": 2360, "tax": 360, "settlement_id": "setl_1",
            "settlement_utr": "UTR1",
        }

    def run_month(self, user=None, expected=200):
        body = {"society_id": self.green.pk, "year": self.now.year, "month": self.now.month}
        return self.data(self.call(user or self.admin, "post", f"{RECON}run/", body), expected)

    def test_report_fills_fee_and_finds_what_was_missed(self):
        order = self.initiate()
        payment = FakeGateway.pay(order["orderId"])
        stranger = {"type": "payment", "entity_id": "pay_zz", "order_id": "order_zz", "amount": 1}
        FakeGateway.settled = [self.item(payment), stranger, {"type": "refund"}]
        FakeGateway.fail = {"order_payments": "unavailable"}
        self.run_month(expected=502)
        FakeGateway.fail = {}
        result = self.run_month()
        self.assertEqual((result["matched"], result["differences"][0]["paymentId"]), (1, "pay_zz"))
        row = self.data(self.call(self.admin, "get", RECON))["data"][0]
        self.assertEqual((row["status"], row["fee"], row["settlementUtr"]), ("paid", "23.60", "UTR1"))
        # The fund received the gross amount and then paid the fee, once however often this runs.
        self.run_month()
        reconcile_daily()
        fee = Expense.objects.get()
        self.assertEqual((fee.status, fee.amount, fee.created_by), ("approved", Decimal("23.60"), None))
        self.assertEqual(self.balance(), Decimal("976.40"))
        call_command("check_fund_balances", stdout=StringIO())

    def test_a_fee_waits_for_money_in_the_fund(self):
        order = self.paid()
        payment = FakeGateway.payments[GatewayTransaction.objects.get(pk=order["transactionId"]).payment_id]
        self.refund(order, key="all")
        FakeGateway.settled = [self.item(payment)]
        with self.assertLogs("smly_apps.finance.fees"):
            self.run_month()
        self.assertFalse(Expense.objects.exists())
        self.cash("50.00", bill=self.bill(flat=self.second))
        self.run_month()
        self.assertEqual(Expense.objects.get().amount, Decimal("23.60"))

    def test_recheck_finds_a_payment_nobody_reported(self):
        order = self.initiate()
        FakeGateway.pay(order["orderId"])
        url = f"transactions/{order['transactionId']}/reconcile/"
        self.api(self.resident, "post", url, {}, 403)
        self.assertEqual(self.api(self.admin, "post", url, {})["status"], "paid")

    def test_scheduled_recheck(self):
        order = self.initiate()
        FakeGateway.pay(order["orderId"])
        recheck_open_payments()
        self.assertEqual(self.state(), ("paid", "0.00"))

    def test_who_may_reconcile(self):
        for user in (self.resident, self.guard):
            self.run_month(user, 403)
            self.data(self.call(user, "get", RECON), 403)


class PaymentConcurrencyTests(TransactionTestCase):
    serialized_rollback = True

    def setUp(self):
        FakeGateway.reset()
        self.society = make_society("RWP", "PAYRACE")
        self.rwp = make_user("9500000001")
        make_member(self.rwp, Roles.rwp_super_admin, organization=self.society.organization)
        flat = make_flats(self.society, ["1"])[0]
        self.resident = make_resident(self.society, flat, "9500000002")
        fund = Fund.objects.create(society=self.society, name="M", fund_type="maintenance")
        category = self.send(self.rwp, BASE + "categories/", {"society_id": self.society.pk, "name": "U"})[1]
        bill = self.send(self.rwp, BASE + "bills/", {
            "flat_id": flat.pk, "fund_id": fund.pk,
            "lines": [{"category_id": category["categoryId"], "amount": "100.00"}],
        }, HTTP_IDEMPOTENCY_KEY="race-bill")[1]
        client = self.client_for(self.rwp)
        client.put(PAY + "account/", {
            "society_id": self.society.pk, "key_id": "rzp_test_abc", "key_secret": KEY_SECRET,
            "webhook_secret": HOOK_SECRET, "confirm": True,
        }, format="json")
        self.order = self.send(self.resident, PAY + "initiate/", {"bill_id": bill["billId"]})[1]

    @staticmethod
    def client_for(user) -> APIClient:
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token_for(user)}")
        return client

    def send(self, user, url, body, **headers) -> tuple:
        response = self.client_for(user).post(url, body, format="json", **headers)
        return response.status_code, response.json().get("data")

    def together(self, *calls) -> list:
        barrier, results = threading.Barrier(len(calls)), [None] * len(calls)

        def run(index, call):
            barrier.wait()
            try:
                results[index] = call()
            finally:
                connection.close()

        threads = [threading.Thread(target=run, args=item) for item in enumerate(calls)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)
        return results

    def test_verify_and_webhook_at_once_then_two_refunds(self):
        payment = FakeGateway.pay(self.order["orderId"])
        message = f"{self.order['orderId']}|{payment['id']}".encode()
        verify = {
            "transaction_id": self.order["transactionId"], "razorpay_payment_id": payment["id"],
            "razorpay_signature": signature(KEY_SECRET, message),
        }
        body = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": payment}}}).encode()
        path = f"{PAY}webhook/razorpay/{GatewayAccount.objects.get().webhook_ref}/"

        def hook():
            return APIClient().post(
                path, data=body, content_type="application/json",
                HTTP_X_RAZORPAY_SIGNATURE=signature(HOOK_SECRET, body),
            ).status_code

        results = self.together(lambda: self.send(self.resident, PAY + "verify/", verify)[0], hook)
        self.assertEqual(results, [200, 200])
        self.assertEqual((LedgerEntry.objects.count(), BillPayment.objects.count()), (1, 1))

        def refund(key):
            data = {"transaction_id": self.order["transactionId"], "reason": "x"}
            return self.send(self.rwp, PAY + "refunds/", data, HTTP_IDEMPOTENCY_KEY=key)[0]

        self.assertEqual(sorted(self.together(lambda: refund("a"), lambda: refund("b"))), [201, 409])
        self.assertEqual(Fund.objects.get().balance, 0)
