"""Stands in for Razorpay. State is on the class so a test can set it up and read it."""
import itertools

from smly_apps.payments.errors import GatewayRejected, GatewayUnavailable


class FakeGateway:
    orders: dict = {}
    payments: dict = {}
    refunds: dict = {}
    settled: list = []
    fail: dict = {}
    """Method name to "rejected" or "unavailable"."""
    ids = itertools.count(1)

    def __init__(self, account) -> None:
        self.account = account

    @classmethod
    def reset(cls) -> None:
        cls.orders, cls.payments, cls.refunds, cls.settled, cls.fail = {}, {}, {}, [], {}

    @classmethod
    def pay(cls, order_id: str, status: str = "captured", **changes) -> dict:
        order = cls.orders[order_id]
        payment = {
            "id": f"pay_{next(cls.ids)}", "order_id": order_id, "amount": order["amount"], "currency": "INR",
            "status": status, "captured": status == "captured", **changes,
        }
        cls.payments[payment["id"]] = payment
        return payment

    def _check(self, name: str) -> None:
        kind = self.fail.get(name)
        if kind == "rejected":
            raise GatewayRejected
        if kind == "unavailable":
            raise GatewayUnavailable

    def check(self) -> None:
        self._check("check")

    def create_order(self, amount: int, receipt: str, notes: dict) -> dict:
        self._check("create_order")
        order = {"id": f"order_{next(self.ids)}", "amount": amount, "receipt": receipt}
        self.orders[order["id"]] = order
        return order

    def fetch_payment(self, payment_id: str) -> dict:
        self._check("fetch_payment")
        if payment_id not in self.payments:
            raise GatewayRejected
        return self.payments[payment_id]

    def order_payments(self, order_id: str) -> list:
        self._check("order_payments")
        return [p for p in self.payments.values() if p["order_id"] == order_id]

    def create_refund(self, payment_id: str, amount: int, key: str, notes: dict) -> dict:
        self._check("create_refund")
        # Like Razorpay, the same key gives the same refund.
        if key not in self.refunds:
            self.refunds[key] = {
                "id": f"rfnd_{next(self.ids)}", "payment_id": payment_id, "amount": amount,
                "status": "pending", "notes": notes,
            }
        return self.refunds[key]

    def fetch_refund(self, refund_id: str) -> dict:
        self._check("fetch_refund")
        found = next((r for r in self.refunds.values() if r["id"] == refund_id), None)
        if found is None:
            raise GatewayRejected
        return found

    def settlements(self, year: int, month: int) -> list:
        self._check("settlements")
        return self.settled
