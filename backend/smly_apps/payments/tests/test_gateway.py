"""The real client, with the network replaced: what it sends and how it reads failures."""
import base64
import io
import json
from types import SimpleNamespace
from unittest import mock
from urllib.error import HTTPError, URLError

from django.test import SimpleTestCase, override_settings

from smly_apps.payments import gateway
from smly_apps.payments.crypto import encrypt
from smly_apps.payments.errors import GatewayRejected, GatewayUnavailable, NotConfigured


class GatewayTests(SimpleTestCase):
    def setUp(self):
        account = SimpleNamespace(key_id="rzp_test_abc", key_secret=encrypt("the-secret"))
        self.client_ = gateway.RazorpayGateway(account)

    def send(self, call, answer=None, error=None):
        reply = io.BytesIO(json.dumps(answer or {}).encode())
        with mock.patch.object(gateway, "urlopen", side_effect=error, return_value=reply) as opened:
            result = call()
        return result, opened.call_args.args[0]

    def test_order(self):
        _, request = self.send(lambda: self.client_.create_order(100000, "smly-1", {}), {"id": "order_1"})
        body = json.loads(request.data)
        self.assertEqual(request.full_url, "https://api.razorpay.com/v1/orders")
        self.assertEqual((body["amount"], body["currency"], body["payment"]["capture"]), (100000, "INR", "automatic"))
        expected = "Basic " + base64.b64encode(b"rzp_test_abc:the-secret").decode()
        self.assertEqual(request.get_header("Authorization"), expected)

    def test_refund_carries_the_idempotency_key(self):
        _, request = self.send(lambda: self.client_.create_refund("pay_1", 100, "smly-refund-00000001", {}))
        self.assertEqual(request.full_url, "https://api.razorpay.com/v1/payments/pay_1/refund")
        self.assertEqual(request.get_header("X-refund-idempotency"), "smly-refund-00000001")

    def test_failures(self):
        def http(code):
            return HTTPError("u", code, "x", {}, io.BytesIO(b"{}"))

        for error, expected in (
            (http(400), GatewayRejected), (http(401), GatewayRejected), (http(409), GatewayUnavailable),
            (http(429), GatewayUnavailable), (http(500), GatewayUnavailable), (URLError("down"), GatewayUnavailable),
            (TimeoutError(), GatewayUnavailable),
        ):
            with self.subTest(error=error), self.assertLogs(gateway.logger), self.assertRaises(expected):
                self.send(lambda: self.client_.fetch_payment("pay_1"), error=error)

    def test_an_odd_id_never_reaches_the_address(self):
        with self.assertRaises(GatewayRejected):
            self.client_.fetch_payment("../refunds")

    @override_settings(PAYMENT_ENCRYPTION_KEYS=[])
    def test_without_a_key_nothing_is_read_or_written(self):
        with self.assertRaises(NotConfigured):
            encrypt("x")
