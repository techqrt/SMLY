from smly_apps.finance.models import Fund
from smly_apps.maintenance.models import BillPayment
from smly_apps.notifications.models import Notification
from smly_apps.payments.models import GatewayAccount, GatewayTransaction, Refund
from smly_apps.payments.tests.test_payments import RECON, PaymentTestCase, make_resident
from smly_apps.testsupport.gateway import FakeGateway


class SecondPaymentTests(PaymentTestCase):
    def test_money_already_taken_is_recorded_before_asking_again(self):
        order = self.initiate()
        FakeGateway.pay(order["orderId"])
        self.initiate(expected=409)  # nothing is due any more
        self.assertEqual(self.state(), ("paid", "0.00"))

    def test_another_resident_is_warned(self):
        tenant = make_resident(self.green, self.flat, "9400000002", "tenant")
        self.initiate()
        self.initiate(user=tenant, expected=409)
        self.api(tenant, "post", "initiate/", {"bill_id": self.bill_row["billId"], "confirm": True}, 201)

    def test_a_second_tap_waits_for_the_first_order(self):
        order = self.initiate()
        GatewayTransaction.objects.filter(pk=order["transactionId"]).update(order_id="")
        self.initiate(expected=409)


class NoticeTests(PaymentTestCase):
    def events(self, user) -> list:
        return list(Notification.objects.filter(user=user, event__startswith="payment_").values_list("event", flat=True))

    def test_payer_and_admin_hear_of_held_money_and_refunds(self):
        order = self.initiate()
        self.cash("100.00")
        self.verify(order, FakeGateway.pay(order["orderId"]))
        for user in (self.resident, self.admin):
            self.assertIn("payment_unapplied", self.events(user))
        self.refund(order)
        for user in (self.resident, self.admin):
            self.assertIn("payment_refunded", self.events(user))


class DashboardRefundTests(PaymentTestCase):
    def dashboard(self, order, amount=None, key="dash", **notes):
        row = GatewayTransaction.objects.get(pk=order["transactionId"])
        payment_id, amount = row.payment_id, amount or int(row.amount * 100)
        FakeGateway.refunds[key] = {
            "id": f"rfnd_{key}", "payment_id": payment_id, "amount": amount, "status": "processed", "notes": notes,
        }
        return f"rfnd_{key}"

    def record(self, order, refund_id, key="k1", expected=201, **extra):
        body = {"transaction_id": order["transactionId"], "reason": "Dashboard", "razorpay_refund_id": refund_id}
        return self.api(self.admin, "post", "refunds/", {**body, **extra}, expected, HTTP_IDEMPOTENCY_KEY=key)

    def test_it_is_written_into_the_books_once(self):
        order = self.paid()
        refund_id = self.dashboard(order)
        self.hook("refund.processed", refund=FakeGateway.refunds["dash"])
        self.assertIn("Refunded outside", GatewayTransaction.objects.get().issue)
        shown = self.record(order, refund_id)
        total = self.bill_row["amountDue"]
        self.assertEqual((shown["status"], shown["amount"]), ("processed", total))
        self.assertEqual(self.state(), ("unpaid", total))
        self.assertEqual(Fund.objects.get().balance, 0)
        self.assertEqual(GatewayTransaction.objects.get().issue, "")
        self.record(order, refund_id)  # the same key answers again
        self.record(order, refund_id, key="k2", expected=409)
        self.assertEqual(Refund.objects.count(), 1)

    def test_only_a_real_refund_of_this_payment(self):
        order = self.paid()
        self.record(order, "rfnd_none", expected=400)
        self.record(order, self.dashboard(order, amount=4000), amount="50.00", expected=400)
        self.record(order, self.dashboard(order, key="ours", smly_refund="1"), expected=409)
        self.assertEqual(self.state(), ("paid", "0.00"))

    def test_the_same_amount_twice_needs_confirm(self):
        order = self.paid()
        self.refund(order, amount="20.00")
        self.refund(order, amount="20.00", key="r2", expected=409)
        body = {"transaction_id": order["transactionId"], "reason": "x", "amount": "20.00", "confirm": True}
        self.api(self.admin, "post", "refunds/", body, 201, HTTP_IDEMPOTENCY_KEY="r3")


class AccountSafeguardTests(PaymentTestCase):
    def test_risky_keys_need_confirm(self):
        self.paid()
        self.save_account(key_id="rzp_live_other", confirm=False, expected=409)
        self.save_account(key_id="rzp_test_new", confirm=False, expected=409)
        self.save_account(society_id=self.blue.pk, confirm=False, expected=409)  # Green's key
        self.save_account(confirm=False)  # nothing changes
        self.save_account(key_id="rzp_live_other")

    def test_keys_razorpay_refuses_are_not_saved(self):
        FakeGateway.fail = {"check": "rejected"}
        self.save_account(key_secret="another-secret-1", expected=400)

    def test_disabled_stays_disabled(self):
        self.save_account(is_active=False)
        self.save_account(key_secret="", webhook_secret="")
        self.assertFalse(GatewayAccount.objects.get().is_active)

    def test_the_same_secret_again_keeps_the_old_one(self):
        self.save_account(webhook_secret="a-new-hook-secret")
        self.save_account(webhook_secret="a-new-hook-secret")
        self.hook("something.else")  # still signed with the first secret

    def test_refused_webhooks_show_on_the_account(self):
        path = f"account/?society_id={self.green.pk}"
        self.assertIsNone(self.api(self.rwp, "get", path)["lastRejectedAt"])
        self.hook("x", secret="wrong-secret-0000", expected=400)
        shown = self.api(self.rwp, "get", path)
        self.assertEqual((bool(shown["lastRejectedAt"]), shown["lastAcceptedAt"]), (True, None))
        self.hook("x")
        self.assertTrue(self.api(self.rwp, "get", path)["lastAcceptedAt"])


class OddInputTests(PaymentTestCase):
    def test_a_wrong_shape_is_refused_and_can_be_sent_again(self):
        order = self.initiate()
        payment = FakeGateway.pay(order["orderId"])
        for change in ({"amount": "x"}, {"amount": None}, {"id": {"a": 1}}, {"created_at": 10**20}):
            self.hook("payment.captured", "same", payment={**payment, **change}, expected=400)
        self.assertFalse(BillPayment.objects.exists())
        self.hook("a\x00b", expected=400)
        self.hook("payment.captured", "same", payment=payment)
        self.assertEqual(self.state(), ("paid", "0.00"))

    def test_one_bad_order_or_row_does_not_stop_reconciliation(self):
        order = self.initiate()
        FakeGateway.fail = {"order_payments": "rejected"}
        FakeGateway.settled = [{"type": "payment", "entity_id": "pay_1", "amount": "x"}, "nonsense"]
        body = {"society_id": self.green.pk, "year": 2026, "month": 12}
        shown = self.data(self.call(self.admin, "post", f"{RECON}run/", body), 200)
        self.assertEqual(
            [row["problem"] for row in shown["differences"]],
            ["Razorpay refused to answer for this order", "Unreadable report row"],
        )
        self.assertEqual(shown["differences"][0]["orderId"], order["orderId"])
