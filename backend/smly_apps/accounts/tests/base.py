import re
from datetime import timedelta

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from smly_apps.accounts.models import OtpChallenge
from smly_apps.testsupport.factories import PASSWORD, make_user
from smly_apps.testsupport.sender import MemoryOtpSender

BASE = "/api/v1/auth/"
NEW_PASSWORD = "An0ther-good-pass!"


class AuthTestCase(TestCase):
    def setUp(self):
        cache.clear()
        MemoryOtpSender.outbox.clear()
        self.user = make_user("9000000001", name="Asha")
        self.client = APIClient()

    def post(self, path: str, data: dict | None = None, token: str | None = None, **extra):
        client = APIClient()
        if token:
            client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        return client.post(BASE + path, data or {}, format="json", **extra)

    def get(self, path: str, token: str | None = None):
        client = APIClient()
        if token:
            client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        return client.get(BASE + path)

    def login(self, phone: str = "9000000001", password: str = PASSWORD, device: str = "phone") -> dict:
        response = self.post("login/", {"phone": phone, "password": password, "device_name": device})
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["data"]

    def last_code(self) -> str:
        return re.search(r"code is (\d+)", MemoryOtpSender.outbox[-1][1]).group(1)

    def age_challenges(self, seconds: int = 120) -> None:
        for challenge in OtpChallenge.objects.all():
            OtpChallenge.objects.filter(pk=challenge.pk).update(
                created_at=challenge.created_at - timedelta(seconds=seconds)
            )

    def challenge(self, path: str, data: dict) -> str:
        response = self.post(path, data)
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()["data"]["challengeId"]

    @staticmethod
    def wrong(code: str) -> str:
        return "000000" if code != "000000" else "111111"
