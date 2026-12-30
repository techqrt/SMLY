import threading
from datetime import timedelta
from unittest import mock

from django.test import override_settings
from django.utils import timezone

from smly_apps.access.models import Membership
from smly_apps.accounts.models import OtpChallenge, User
from smly_apps.accounts.tests.base import NEW_PASSWORD, AuthTestCase
from smly_apps.testsupport.sender import MemoryOtpSender

NEW = {"name": "Ravi", "phone": "9000000002", "password": NEW_PASSWORD}


class RegistrationTests(AuthTestCase):
    def test_no_user_until_the_code_is_verified_and_no_role_after(self):
        challenge = self.challenge("register/", {**NEW, "role": "rwp_super_admin", "is_staff": True})
        self.assertFalse(User.objects.filter(phone="+919000000002").exists())
        response = self.post("verify-otp/", {"challenge_id": challenge, "code": self.last_code()})
        self.assertEqual(response.status_code, 200, response.content)
        user = User.objects.get(phone="+919000000002")
        self.assertEqual((user.name, user.is_staff, user.is_superuser), ("Ravi", False, False))
        self.assertIsNotNone(user.phone_verified_at)
        self.assertTrue(user.check_password(NEW_PASSWORD))
        self.assertFalse(Membership.objects.filter(user=user).exists())

    def test_register_by_email(self):
        data = {"name": "Ravi", "email": "Ravi@Example.com", "password": NEW_PASSWORD}
        challenge = self.challenge("register/", data)
        self.post("verify-otp/", {"challenge_id": challenge, "code": self.last_code()})
        self.assertIsNotNone(User.objects.get(email="ravi@example.com").email_verified_at)

    def test_existing_account_looks_the_same_and_is_not_changed(self):
        response = self.post("register/", {**NEW, "phone": "9000000001"})
        new = self.post("register/", NEW)
        self.assertEqual(response.status_code, new.status_code)
        self.assertEqual(response.json()["message"], new.json()["message"])
        self.assertEqual(response.json()["data"].keys(), new.json()["data"].keys())
        self.assertNotIn("code is", MemoryOtpSender.outbox[0][1])
        self.user.refresh_from_db()
        self.assertFalse(self.user.check_password(NEW_PASSWORD))

    def test_invalid_input(self):
        for data in (
            {},
            {**NEW, "password": "123"},
            {**NEW, "phone": "12"},
            {**NEW, "email": "a@example.com"},
            {"name": "x", "password": NEW_PASSWORD},
        ):
            with self.subTest(data=data):
                self.assertEqual(self.post("register/", data).status_code, 400)
        self.assertFalse(OtpChallenge.objects.exists())


class OtpLoginTests(AuthTestCase):
    def test_success_and_code_is_single_use(self):
        challenge = self.challenge("send-otp/", {"phone": "9000000001"})
        body = {"challenge_id": challenge, "code": self.last_code()}
        first = self.post("verify-otp/", body)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["data"]["user"]["phone"], "+919000000001")
        self.assertEqual(self.post("verify-otp/", body).status_code, 400)

    def test_unknown_and_inactive_accounts_get_the_same_answer_and_no_code(self):
        self.user.deactivate()
        for phone in ("9000000001", "9000000099"):
            with self.subTest(phone=phone):
                self.assertEqual(self.post("send-otp/", {"phone": phone}).status_code, 200)
        self.assertEqual(MemoryOtpSender.outbox, [])

    def test_wrong_tries_are_counted_and_capped(self):
        challenge = self.challenge("send-otp/", {"phone": "9000000001"})
        code = self.last_code()
        for _ in range(5):
            response = self.post("verify-otp/", {"challenge_id": challenge, "code": self.wrong(code)})
            self.assertEqual(response.status_code, 400)
        self.assertEqual(OtpChallenge.objects.get(pk=challenge).attempts, 5)
        self.assertEqual(self.post("verify-otp/", {"challenge_id": challenge, "code": code}).status_code, 400)

    def test_expired_code(self):
        challenge = self.challenge("send-otp/", {"phone": "9000000001"})
        later = timezone.now() + timedelta(seconds=301)
        with mock.patch("smly_apps.accounts.otp.timezone.now", return_value=later):
            response = self.post("verify-otp/", {"challenge_id": challenge, "code": self.last_code()})
        self.assertEqual(response.status_code, 400)

    def test_new_code_cancels_the_old_one(self):
        old = self.challenge("send-otp/", {"phone": "9000000001"})
        old_code = self.last_code()
        self.age_challenges()
        self.challenge("send-otp/", {"phone": "9000000001"})
        self.assertEqual(self.post("verify-otp/", {"challenge_id": old, "code": old_code}).status_code, 400)

    def test_resend_and_hourly_limits(self):
        self.challenge("send-otp/", {"phone": "9000000001"})
        self.assertEqual(self.post("send-otp/", {"phone": "+91 90000 00001"}).status_code, 429)
        for _ in range(4):
            self.age_challenges()
            self.challenge("send-otp/", {"phone": "9000000001"})
        self.age_challenges()
        self.assertEqual(self.post("send-otp/", {"phone": "9000000001"}).status_code, 429)

    @override_settings(OTP_MAX_REGISTRATIONS_PER_HOUR=2)
    def test_registrations_are_capped_across_numbers(self):
        def register(phone):
            data = {"phone": phone, "name": "New", "password": NEW_PASSWORD}
            return self.post("register/", data).status_code

        self.assertEqual([register("9000000011"), register("9000000012")], [200, 200])
        self.assertEqual(register("9000000013"), 429)
        # Known numbers get the same answer, and signing in is not affected.
        self.assertEqual(register("9000000001"), 429)
        self.assertEqual(self.post("send-otp/", {"phone": "9000000001"}).status_code, 200)

    def test_zero_after_the_country_code_is_refused(self):
        for phone in ("+91 09000000001", "0900000001"):
            self.assertEqual(self.post("send-otp/", {"phone": phone}).status_code, 400, phone)

    @override_settings(OTP_SEND_IN_BACKGROUND=True)
    def test_reply_does_not_wait_for_the_sms(self):
        release, sent = threading.Event(), threading.Event()

        def slow(sender, identifier, message):
            release.wait(5)
            sent.set()

        with mock.patch.object(MemoryOtpSender, "send", slow):
            self.challenge("send-otp/", {"phone": "9000000001"})
            self.assertFalse(sent.is_set())
            release.set()
            self.assertTrue(sent.wait(5))

    def test_reset_code_cannot_sign_in(self):
        challenge = self.challenge("forgot-password/", {"phone": "9000000001"})
        response = self.post("verify-otp/", {"challenge_id": challenge, "code": self.last_code()})
        self.assertEqual(response.status_code, 400)

    def test_code_is_not_stored_or_returned(self):
        response = self.post("send-otp/", {"phone": "9000000001"})
        code = self.last_code()
        self.assertNotEqual(OtpChallenge.objects.get().code_hash, code)
        self.assertNotIn(f'"{code}"', response.content.decode())
