from smly_apps.audit.models import AuditLog
from smly_apps.organizations.models import Society
from smly_apps.organizations.tests.base import SOCIETIES, SUPER, OrganizationTestCase

NEW = {"name": "Palm Heights", "code": "PALM", "city": "Pune"}


class SocietyTests(OrganizationTestCase):
    def test_create_on_both_paths(self):
        for url, code in ((f"{SUPER}societies/", "PALM"), (SOCIETIES, "PALM2")):
            data = self.data(self.call(self.rwp, "post", url, {**NEW, "code": code, "name": code}), 201)
            society = Society.objects.get(pk=data["societyId"])
            self.assertEqual((society.organization, society.city), (self.organization, "Pune"))
        self.assertEqual(AuditLog.objects.filter(action="society_created").count(), 2)

    def test_duplicate_code_and_invalid_input(self):
        self.data(self.call(self.rwp, "post", SOCIETIES, {**NEW, "code": "green"}), 409)
        for body in ({}, {**NEW, "code": "a b"}, {**NEW, "contact_email": "no"}, {**NEW, "contact_phone": "abc"}):
            with self.subTest(body=body):
                self.data(self.call(self.rwp, "post", SOCIETIES, body), 400)

    def test_code_cannot_change_and_empty_update_is_refused(self):
        url = f"{SOCIETIES}{self.green.pk}/"
        self.data(self.call(self.rwp, "patch", url, {"code": "NEW"}), 400)
        self.data(self.call(self.rwp, "patch", url, {}), 400)

    def test_society_admin_changes_only_address_and_contacts(self):
        url = f"{SOCIETIES}{self.green.pk}/"
        data = self.data(self.call(self.admin, "patch", url, {"address": "1 Road", "contact_phone": "022 2400 1234"}))
        self.assertEqual(data["address"], "1 Road")
        for body in ({"name": "Mine"}, {"is_active": False}, {"city": "x", "name": "Mine"}):
            with self.subTest(body=body):
                self.data(self.call(self.admin, "patch", url, body), 403)
        self.green.refresh_from_db()
        self.assertEqual((self.green.name, self.green.is_active, self.green.city), ("Society GREEN", True, ""))
        entry = AuditLog.objects.get(action="society_updated")
        self.assertEqual((entry.old_values["address"], entry.new_values["address"]), ("", "1 Road"))
        self.assertEqual((entry.society_id, entry.actor_id), (self.green.pk, self.admin.pk))

    def test_admin_role_elsewhere_gives_no_edit_on_an_owned_flat(self):
        from smly.constants import Roles
        from smly_apps.testsupport.factories import make_member

        make_member(self.admin, Roles.owner, self.blue)
        url = f"{SOCIETIES}{self.blue.pk}/"
        self.data(self.call(self.admin, "get", url))
        self.data(self.call(self.admin, "patch", url, {"city": "x"}), 404)

    def test_deactivate_removes_access_keeps_data_and_can_be_undone(self):
        url = f"{SOCIETIES}{self.green.pk}/"
        self.data(self.call(self.rwp, "delete", url))
        self.data(self.call(self.rwp, "delete", url))
        self.assertEqual(AuditLog.objects.filter(action="society_deactivated").count(), 1)
        for user in (self.admin, self.owner):
            self.data(self.call(user, "get", url), 403)
        self.assertFalse(self.data(self.call(self.rwp, "get", url))["isActive"])
        rows = self.data(self.call(self.rwp, "get", f"{SUPER}societies/?filter_key=isActive&filter_value=false"))
        self.assertEqual([row["code"] for row in rows["data"]], ["GREEN"])
        self.data(self.call(self.rwp, "patch", url, {"is_active": True}))
        self.data(self.call(self.admin, "get", url))

    def test_list_search_sort_and_allowlist(self):
        self.assertEqual(self.names(self.rwp, f"{SOCIETIES}?search_key=blu"), ["Society BLUE"])
        self.assertEqual(
            self.names(self.rwp, f"{SOCIETIES}?sort_by=code&sort_order=desc"), ["Society GREEN", "Society BLUE"]
        )
        for query in ("sort_by=settings", "filter_key=organization&filter_value=1", "filter_key=isActive&filter_value=x"):
            with self.subTest(query=query):
                self.data(self.call(self.rwp, "get", f"{SOCIETIES}?{query}"), 400)


REMINDERS = {"due_reminders": True, "reminder_days_before": 3, "reminder_repeat_days": 7}
SWITCHES = {"staff_attendance": True, "domestic_workers": False, "common_chat": True}


class SettingsTests(OrganizationTestCase):
    def settings_at(self, url: str) -> dict:
        data = self.data(self.call(self.admin, "get", url))
        del data["updatedAt"]
        return data

    def test_defaults_then_organization_then_society(self):
        url = f"{SOCIETIES}{self.green.pk}/settings/"
        self.assertEqual(self.settings_at(url), {"timezone": "Asia/Kolkata", "currency": "INR", "work_approval_limit": None, **REMINDERS, **SWITCHES})
        self.data(self.call(self.rwp, "patch", f"{SUPER}settings/", {"currency": "AED", "timezone": "Asia/Dubai"}))
        self.data(self.call(self.admin, "patch", url, {"currency": "USD"}))
        self.assertEqual(self.settings_at(url), {"timezone": "Asia/Dubai", "currency": "USD", "work_approval_limit": None, **REMINDERS, **SWITCHES})
        self.assertEqual(AuditLog.objects.filter(action="society_settings_updated").count(), 1)

    def test_unknown_key_or_bad_value(self):
        for url in (f"{SUPER}settings/", f"{SOCIETIES}{self.green.pk}/settings/"):
            for body in ({}, {"penalty": 1}, {"currency": "rupees"}, {"timezone": "Mars/Base"}, {"currency": None}):
                with self.subTest(url=url, body=body):
                    self.data(self.call(self.rwp, "patch", url, body), 400)

    def test_organization_update(self):
        url = f"{SUPER}organizations/{self.organization.pk}/"
        data = self.data(self.call(self.rwp, "patch", url, {"address": "HQ", "settings": {"x": 1}}))
        self.assertEqual(data["address"], "HQ")
        self.organization.refresh_from_db()
        self.assertEqual(self.organization.settings, {})
        self.assertEqual(AuditLog.objects.filter(action="organization_updated").count(), 1)
