import json
from unittest import mock

from rest_framework.settings import api_settings
from rest_framework.test import APIClient

from smly.constants import Roles
from smly_apps.accounts.models import UserSession
from smly_apps.accounts.tests.base import BASE, BASE, NEW_PASSWORD, AuthTestCase
from smly_apps.accounts.throttles import IdentifierThrottle, IpThrottle
from smly_apps.audit.models import AuditLog
from smly_apps.testsupport.factories import PASSWORD, make_member, make_society, make_user


class LoginTests(AuthTestCase):
    def test_phone_in_any_format_and_email(self):
        self.user.email = "asha@example.com"
        self.user.save()
        for data in ({"phone": "+91 90000-00001"}, {"email": "ASHA@example.com"}):
            response = self.post("login/", {**data, "password": PASSWORD})
            self.assertEqual(response.status_code, 200, response.content)

    def test_every_failure_is_the_same_401(self):
        inactive = make_user("9000000003", is_active=False)
        cases = (("9000000001", "wrong"), ("9000000099", PASSWORD), (inactive.phone, PASSWORD))
        bodies = set()
        for phone, password in cases:
            response = self.post("login/", {"phone": phone, "password": password})
            self.assertEqual(response.status_code, 401)
            bodies.add(response.content)
        self.assertEqual(len(bodies), 1)
        self.assertEqual(AuditLog.objects.filter(action="login_failed").count(), 2)

    def test_stale_token_does_not_block_signing_in(self):
        data = {"phone": "9000000001", "password": PASSWORD}
        self.assertEqual(self.post("login/", data, token="garbage").status_code, 200)

    RATES = {"auth_identifier": "10/hour", "auth_login": "3/hour", "auth_login_total": "5/hour"}

    def attempt(self, address: str, password: str = "no") -> int:
        data = {"phone": "9000000001", "password": password}
        return self.post("login/", data, REMOTE_ADDR=address).status_code

    def test_one_address_cannot_lock_the_owner_out(self):
        with mock.patch.object(IdentifierThrottle, "THROTTLE_RATES", self.RATES):
            statuses = [self.attempt("10.0.0.1") for _ in range(8)]
            self.assertEqual(statuses, [401] * 3 + [429] * 5)
            self.assertEqual(self.attempt("10.0.0.2", PASSWORD), 200)

    def test_attempts_on_one_account_are_limited_across_addresses(self):
        with mock.patch.object(IdentifierThrottle, "THROTTLE_RATES", self.RATES):
            statuses = [self.attempt(f"10.0.0.{n}") for n in range(6)]
        self.assertEqual(statuses, [401] * 5 + [429])

    def test_wrong_passwords_do_not_block_codes(self):
        with mock.patch.object(IdentifierThrottle, "THROTTLE_RATES", self.RATES):
            for n in range(6):
                self.attempt(f"10.0.0.{n}")
            for path in ("send-otp/", "forgot-password/"):
                self.age_challenges()
                self.assertEqual(self.post(path, {"phone": "9000000001"}).status_code, 200, path)

    def test_unicode_password_matches_either_typed_form(self):
        composed, decomposed = "Caf\u00e9-\u095bmeen-4417", "Cafe\u0301-\u091c\u093cmeen-4417"
        token = self.login()["accessToken"]
        data = {"current_password": PASSWORD, "new_password": decomposed}
        self.assertEqual(self.post("change-password/", data, token=token).status_code, 200)
        self.login(password=composed)
        self.login(password=decomposed)

    def test_oversized_request_is_refused_not_an_error(self):
        response = self.post("login/", {"phone": "9000000001", "password": "x" * 3_000_000})
        self.assertEqual(response.status_code, 413, response.content[:200])
        many = "&".join(f"f{n}=1" for n in range(1500))
        response = self.client.post(BASE + "login/", many, content_type="application/x-www-form-urlencoded")
        self.assertIn(response.status_code, (400, 413), response.content[:200])

    def test_forwarded_header_does_not_dodge_the_ip_limit(self):
        self.assertEqual(api_settings.NUM_PROXIES, 0)
        with mock.patch.object(IpThrottle, "THROTTLE_RATES", {"auth_ip": "2/minute"}):
            statuses = [
                self.post("login/", {"phone": f"900000010{n}", "password": "no"}, HTTP_X_FORWARDED_FOR=f"1.1.1.{n}")
                .status_code
                for n in range(3)
            ]
        self.assertEqual(statuses, [401, 401, 429])


class SessionTests(AuthTestCase):
    def test_refresh_rotates_and_reuse_ends_the_session(self):
        first = self.login()
        second = self.post("refresh-token/", {"refresh_token": first["refreshToken"]})
        self.assertEqual(second.status_code, 200, second.content)
        second = second.json()["data"]
        self.assertNotEqual(second["refreshToken"], first["refreshToken"])
        self.assertEqual(second["sessionId"], first["sessionId"])
        self.assertEqual(self.get("profile/", second["accessToken"]).status_code, 200)

        self.assertEqual(self.post("refresh-token/", {"refresh_token": first["refreshToken"]}).status_code, 401)
        self.assertIsNotNone(UserSession.objects.get().revoked_at)
        self.assertEqual(self.post("refresh-token/", {"refresh_token": second["refreshToken"]}).status_code, 401)
        self.assertEqual(self.get("profile/", second["accessToken"]).status_code, 401)
        self.assertTrue(AuditLog.objects.filter(action="refresh_token_reused").exists())

    def test_tokens_cannot_stand_in_for_each_other(self):
        tokens = self.login()
        self.assertEqual(self.get("profile/", tokens["refreshToken"]).status_code, 401)
        self.assertEqual(self.post("refresh-token/", {"refresh_token": tokens["accessToken"]}).status_code, 401)

    def test_logout_blocks_the_access_token_and_leaves_other_devices(self):
        one, two = self.login(device="one"), self.login(device="two")
        self.assertEqual(self.post("logout/", token=one["accessToken"]).status_code, 200)
        self.assertEqual(self.get("profile/", one["accessToken"]).status_code, 401)
        self.assertEqual(self.post("refresh-token/", {"refresh_token": one["refreshToken"]}).status_code, 401)
        self.assertEqual(self.get("profile/", two["accessToken"]).status_code, 200)

    def test_list_and_revoke_own_sessions_only(self):
        one, two = self.login(device="one"), self.login(device="two")
        other = make_user("9000000005")
        theirs = self.login(phone=other.phone)

        rows = self.get("sessions/?sort_by=createdAt", one["accessToken"]).json()["data"]["data"]
        self.assertEqual([(r["deviceName"], r["isCurrent"]) for r in rows], [("one", True), ("two", False)])

        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {one['accessToken']}")
        self.assertEqual(client.delete(f"{BASE}sessions/{theirs['sessionId']}/").status_code, 404)
        self.assertEqual(client.delete(f"{BASE}sessions/{two['sessionId']}/").status_code, 200)
        self.assertEqual(self.get("profile/", two["accessToken"]).status_code, 401)
        self.assertEqual(self.get("profile/", theirs["accessToken"]).status_code, 200)

    def test_signed_in_endpoints_need_a_token(self):
        for method, path in (
            ("get", "profile/"), ("put", "profile/update/"), ("get", "roles/"), ("get", "sessions/"),
            ("post", "logout/"), ("post", "change-password/"),
            ("delete", "sessions/00000000-0000-0000-0000-000000000000/"),
        ):
            with self.subTest(path=path):
                self.assertEqual(getattr(APIClient(), method)(BASE + path).status_code, 401)


class PasswordTests(AuthTestCase):
    def test_reset_sets_the_password_and_ends_every_session(self):
        tokens = self.login()
        challenge = self.challenge("forgot-password/", {"phone": "9000000001"})
        body = {"challenge_id": challenge, "code": self.last_code(), "new_password": "123"}
        self.assertEqual(self.post("reset-password/", body).status_code, 400)
        body["new_password"] = NEW_PASSWORD  # the weak try did not use up the code
        self.assertEqual(self.post("reset-password/", body).status_code, 200)
        self.assertEqual(self.get("profile/", tokens["accessToken"]).status_code, 401)
        self.login(password=NEW_PASSWORD)

    def test_reset_with_wrong_code_changes_nothing(self):
        challenge = self.challenge("forgot-password/", {"phone": "9000000001"})
        body = {"challenge_id": challenge, "code": self.wrong(self.last_code()), "new_password": NEW_PASSWORD}
        self.assertEqual(self.post("reset-password/", body).status_code, 400)
        self.login()

    def test_change_password_keeps_this_session_only(self):
        here, there = self.login(device="here"), self.login(device="there")
        body = {"current_password": "wrong", "new_password": NEW_PASSWORD}
        self.assertEqual(self.post("change-password/", body, here["accessToken"]).status_code, 400)
        body = {"current_password": PASSWORD, "new_password": "123"}
        self.assertEqual(self.post("change-password/", body, here["accessToken"]).status_code, 400)
        body["new_password"] = NEW_PASSWORD
        self.assertEqual(self.post("change-password/", body, here["accessToken"]).status_code, 200)
        self.assertEqual(self.get("profile/", here["accessToken"]).status_code, 200)
        self.assertEqual(self.get("profile/", there["accessToken"]).status_code, 401)


class ProfileTests(AuthTestCase):
    def test_profile_and_roles_show_only_own_memberships(self):
        society = make_society("Org A", "GREEN")
        make_member(self.user, Roles.owner, society)
        make_member(make_user("9000000007"), Roles.society_admin, society)
        token = self.login()["accessToken"]
        memberships = self.get("profile/", token).json()["data"]["memberships"]
        self.assertEqual([(m["role"], m["societyName"]) for m in memberships], [("owner", "Society GREEN")])
        self.assertEqual(self.get("roles/", token).json()["data"], memberships)

    def test_only_the_name_can_be_changed(self):
        token = self.login()["accessToken"]
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        body = {"name": "New", "phone": "9999999999", "is_staff": True}
        for method in (client.put, client.patch):
            self.assertEqual(method(f"{BASE}profile/update/", body, format="json").status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual((self.user.name, self.user.phone, self.user.is_staff), ("New", "+919000000001", False))

    def test_audit_holds_no_secrets(self):
        tokens = self.login()
        self.post("refresh-token/", {"refresh_token": tokens["refreshToken"]})
        dump = json.dumps(list(AuditLog.objects.values("old_values", "new_values")), default=str)
        for secret in (PASSWORD, tokens["refreshToken"], tokens["accessToken"]):
            self.assertNotIn(secret, dump)
