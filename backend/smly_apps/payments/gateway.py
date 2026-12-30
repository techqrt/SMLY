"""The calls made to Razorpay. Tests swap this class through `PAYMENT_GATEWAY`."""
import base64
import hashlib
import hmac
import json
import logging
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.utils.module_loading import import_string

from smly_apps.payments.crypto import decrypt
from smly_apps.payments.errors import GatewayRejected, GatewayUnavailable

logger = logging.getLogger(__name__)

BASE_URL = "https://api.razorpay.com/v1/"
CAPTURE_MINUTES = 7200
TIMEOUT_SECONDS = 10


def signature(secret: str, message: bytes) -> str:
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def signature_matches(secret: str, message: bytes, given: str) -> bool:
    return hmac.compare_digest(signature(secret, message).encode(), given.encode())


class RazorpayGateway:
    def __init__(self, account) -> None:
        self.key_id = account.key_id
        self._secret = decrypt(account.key_secret)

    def check(self) -> None:
        """Raises unless Razorpay accepts the keys."""
        self._call("orders?count=1")

    def create_order(self, amount: int, receipt: str, notes: dict) -> dict:
        capture = {
            "capture": "automatic",
            "capture_options": {
                "automatic_expiry_period": CAPTURE_MINUTES,
                "manual_expiry_period": CAPTURE_MINUTES,
                "refund_speed": "normal",
            },
        }
        body = {"amount": amount, "currency": "INR", "receipt": receipt, "notes": notes, "payment": capture}
        return self._call("orders", body)

    def fetch_payment(self, payment_id: str) -> dict:
        return self._call(f"payments/{self._safe(payment_id)}")

    def order_payments(self, order_id: str) -> list:
        return self._call(f"orders/{self._safe(order_id)}/payments")["items"]

    def create_refund(self, payment_id: str, amount: int, key: str, notes: dict) -> dict:
        return self._call(
            f"payments/{self._safe(payment_id)}/refund",
            {"amount": amount, "speed": "normal", "notes": notes},
            {"X-Refund-Idempotency": key},
        )

    def fetch_refund(self, refund_id: str) -> dict:
        return self._call(f"refunds/{self._safe(refund_id)}")

    def settlements(self, year: int, month: int) -> list:
        items, skip = [], 0
        while True:
            query = urlencode({"year": year, "month": f"{month:02d}", "count": 1000, "skip": skip})
            page = self._call(f"settlements/recon/combined?{query}")["items"]
            items += page
            if len(page) < 1000:
                return items
            skip += 1000

    @staticmethod
    def _safe(identifier: str) -> str:
        """Ids go into the address, so nothing but Razorpay's own characters."""
        if not identifier.replace("_", "").isalnum():
            raise GatewayRejected
        return identifier

    def _call(self, path: str, body: dict | None = None, headers: dict | None = None) -> dict:
        token = base64.b64encode(f"{self.key_id}:{self._secret}".encode()).decode()
        request = Request(
            BASE_URL + path,
            data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": f"Basic {token}", "Content-Type": "application/json", **(headers or {})},
        )
        try:
            with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                return json.load(response)
        except HTTPError as error:
            logger.warning("Razorpay answered %s for %s", error.code, path.split("?")[0])
            # 409 and 429 ask for a later retry.
            if 400 <= error.code < 500 and error.code not in (409, 429):
                raise GatewayRejected from None
            raise GatewayUnavailable from None
        except (URLError, TimeoutError, ValueError, OSError):
            logger.warning("Razorpay did not answer for %s", path.split("?")[0])
            raise GatewayUnavailable from None


def gateway_for(account):
    return import_string(settings.PAYMENT_GATEWAY)(account)
