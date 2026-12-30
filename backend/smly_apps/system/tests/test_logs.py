import datetime as dt

from smly.constants import Roles
from smly_apps.audit.models import AuditLog
from smly_apps.audit.writer import record_audit
from smly_apps.organizations.tests.base import OrganizationTestCase
from smly_apps.testsupport.factories import make_member, make_user

SYSTEM = "/api/v1/system/"
SUPER = "/api/v1/super-admin/"


class LogTestCase(OrganizationTestCase):
    def setUp(self):
        super().setUp()
        self.green_entry = self.entry(self.green, "fund_created", new_values={"name": "Sinking", "api_key": "x"})
        self.blue_entry = self.entry(self.blue, "fund_created")
        self.other_entry = self.entry(self.other, "fund_created")
        self.organization_entry = record_audit(
            "organization_updated", self.organization, self.rwp, organization_id=self.organization.pk
        )

    def entry(self, society, action, **values):
        return record_audit(
            action, society, self.rwp, organization_id=society.organization_id, society_id=society.pk, **values
        )

    def get(self, user, path, expected=200, base=SYSTEM, **headers):
        return self.data(self.call(user, "get", base + path, **headers), expected)

    def ids(self, user, path="audit-logs/?limit=100", **more) -> set:
        return {row["logId"] for row in self.get(user, path, **more)["data"]}


class AuditLogTests(LogTestCase):
    def test_each_reader_sees_their_own(self):
        self.assertEqual(self.ids(self.admin), {self.green_entry.pk})
        everything = {self.green_entry.pk, self.blue_entry.pk, self.organization_entry.pk}
        self.assertEqual(self.ids(self.rwp), everything)
        self.assertEqual(self.ids(self.rwp, base=SUPER), everything)
        self.assertEqual(self.ids(self.rwp, HTTP_X_SOCIETY_ID=str(self.blue.pk)), {self.blue_entry.pk})

    def test_another_society_is_not_found(self):
        for entry in (self.blue_entry, self.organization_entry, self.other_entry):
            self.get(self.admin, f"audit-logs/{entry.pk}/", 404)
        self.get(self.admin, f"audit-logs/?society_id={self.blue.pk}", 404)
        self.get(self.rwp, f"audit-logs/{self.other_entry.pk}/", 404)

    def test_who_is_refused(self):
        for user in (self.owner, self.guard, self.nobody):
            for path in ("audit-logs/", "activity-logs/", f"audit-logs/{self.green_entry.pk}/", "settings/"):
                self.get(user, path, 403)
        self.get(self.admin, "audit-logs/", 403, base=SUPER)
        self.get(self.admin, "settings/", 403)

    def test_secrets_stay_hidden_and_entries_cannot_be_written(self):
        detail = self.get(self.admin, f"audit-logs/{self.green_entry.pk}/")
        self.assertEqual(detail["newValues"], {"name": "Sinking", "api_key": "[redacted]"})
        self.assertEqual(detail["actorId"], self.rwp.pk)
        for method in ("post", "patch", "delete"):
            response = self.call(self.rwp, method, f"{SYSTEM}audit-logs/{self.green_entry.pk}/", {})
            self.assertEqual(response.status_code, 405)

    def test_filters_and_pages(self):
        self.entry(self.green, "fund_updated")
        self.assertEqual(len(self.ids(self.admin, "audit-logs/?action=fund_updated")), 1)
        self.assertEqual(len(self.ids(self.admin, "audit-logs/?record_type=organizations.society")), 2)
        self.assertEqual(self.ids(self.admin, f"audit-logs/?actor_id={self.admin.pk}"), set())
        page = self.get(self.admin, "audit-logs/?limit=1")
        self.assertEqual((page["totalCount"], page["totalPage"]), (2, 2))
        day = dt.date.today()
        self.assertEqual(self.ids(self.admin, f"audit-logs/?to_date={day - dt.timedelta(days=2)}"), set())
        self.assertEqual(len(self.ids(self.admin, f"audit-logs/?from_date={day - dt.timedelta(days=2)}")), 2)
        self.get(self.admin, "audit-logs/?from_date=2026-02-01&to_date=2026-01-01", 400)


class ActivityLogTests(LogTestCase):
    def setUp(self):
        super().setUp()
        self.stranger = make_user("9100000006")
        make_member(self.stranger, Roles.owner, self.blue)
        self.signed_in = record_audit("login", self.owner, self.owner, new_values={"method": "otp"})
        self.failed = record_audit("login_failed", self.owner)
        self.elsewhere = record_audit("login", self.stranger, self.stranger)
        self.by_rwp = record_audit("login", self.rwp, self.rwp)

    def activity(self, user, query="", **more) -> set:
        return self.ids(user, f"activity-logs/?limit=100{query}", **more)

    def test_a_society_admin_sees_members_sign_ins(self):
        self.assertEqual(self.activity(self.admin), {self.signed_in.pk, self.failed.pk})
        rows = self.get(self.admin, "activity-logs/")["data"]
        self.assertEqual({row["userId"] for row in rows}, {self.owner.pk})
        self.assertEqual(rows[1]["method"], "otp")

    def test_rwp_sees_everyone(self):
        self.assertEqual(
            self.activity(self.rwp),
            {self.signed_in.pk, self.failed.pk, self.elsewhere.pk, self.by_rwp.pk},
        )
        self.assertEqual(self.activity(self.rwp, f"&person_id={self.stranger.pk}"), {self.elsewhere.pk})
        self.assertEqual(self.activity(self.rwp, f"&society_id={self.blue.pk}"), {self.elsewhere.pk})
        self.assertEqual(self.activity(self.rwp, "&action=login_failed"), {self.failed.pk})

    def test_limits_of_a_society_admin(self):
        self.assertEqual(self.activity(self.admin, f"&person_id={self.stranger.pk}"), set())
        self.get(self.admin, f"activity-logs/?society_id={self.blue.pk}", 404)
        # An RWP admin who also lives there is still not shown to the society.
        make_member(self.rwp, Roles.owner, self.green)
        self.assertNotIn(self.by_rwp.pk, self.activity(self.admin))

    def test_a_real_sign_in_appears(self):
        self.owner.set_password("Secret-pass-99")
        self.owner.save()
        body = {"phone": self.owner.phone, "password": "Secret-pass-99"}
        response = self.call(None, "post", "/api/v1/auth/login/", body)
        self.assertEqual(response.status_code, 200, response.content)
        newest = AuditLog.objects.filter(action="login").order_by("-pk").first()
        self.assertIn(newest.pk, self.activity(self.admin))


class SettingsTests(LogTestCase):
    def test_rwp_reads_and_changes_the_organization_settings(self):
        self.data(self.call(self.rwp, "patch", SYSTEM + "settings/", {"reminder_days_before": 5}))
        self.assertEqual(self.get(self.rwp, "settings/")["reminder_days_before"], 5)
        self.assertEqual(self.get(self.rwp, "settings/", base=SUPER)["reminder_days_before"], 5)
