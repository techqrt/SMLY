from smly.constants import Roles
from smly_apps.access.models import Membership
from smly_apps.audit.models import AuditLog
from smly_apps.residents.tests.base import USERS, ResidentTestCase
from smly_apps.staff.models import Staff

SOCIETIES = "/api/v1/societies/"


class StaffTests(ResidentTestCase):
    def hire(self, phone: str = "9300000001", staff_type: str = "guard", user=None, expected: int = 201, **extra):
        body = {"society_id": self.green.pk, "name": "Worker", "staff_type": staff_type, "phone": phone, **extra}
        return self.data(self.call(user or self.admin, "post", f"{USERS}staff/", body), expected)

    def guard_roles(self, phone: str = "9300000001") -> int:
        return Membership.objects.filter(
            user=self.user_of(phone), society=self.green, role__code=Roles.guard, is_active=True
        ).count()

    def test_a_guard_gets_a_sign_in_role_until_they_leave(self):
        staff = self.hire()
        self.assertEqual(self.guard_roles(), 1)
        self.data(self.call(self.admin, "delete", f"{USERS}staff/{staff['staffId']}/"))
        self.data(self.call(self.admin, "delete", f"{USERS}staff/{staff['staffId']}/"))
        self.assertEqual(self.guard_roles(), 0)
        self.hire()
        self.assertEqual(self.guard_roles(), 1)
        self.assertEqual(AuditLog.objects.filter(action="staff_left").count(), 1)

    def test_other_staff_sign_in_with_their_phone(self):
        staff = self.hire(phone="", staff_type="housekeeping")
        self.assertIsNone(staff["userId"])
        url = f"{USERS}staff/{staff['staffId']}/"
        self.assertIsNotNone(self.data(self.call(self.admin, "patch", url, {"phone": "9300000008"}))["userId"])
        self.data(self.call(self.admin, "patch", url, {"phone": "9300000009"}), 400)
        self.assertIsNotNone(self.hire(phone="9300000002", staff_type="maintenance")["userId"])
        held = Membership.objects.filter(user=self.user_of("9300000002"), role__code=Roles.staff)
        self.assertTrue(held.filter(is_active=True).exists())
        self.hire(phone="9300000002", staff_type="other", expected=409)

    def test_rules(self):
        self.hire(phone="", expected=400)
        self.hire(phone="12", expected=400)
        self.hire(joined_on="2999-01-01", expected=400)
        url = f"{USERS}staff/{self.hire()['staffId']}/"
        self.data(self.call(self.admin, "patch", url, {"phone": "9300000009"}), 400)
        self.data(self.call(self.admin, "patch", url, {"staff_type": "other"}), 400)
        self.assertEqual(self.data(self.call(self.admin, "patch", url, {"name": "New"}))["name"], "New")

    def test_access_and_isolation(self):
        staff_id = self.hire()["staffId"]
        for user in (self.guard, self.owner, self.nobody):
            self.hire(user=user, expected=403)
            self.data(self.call(user, "get", f"{USERS}staff/"), 403)
        self.hire(user=self.blue_admin, expected=404)
        self.data(self.call(self.blue_admin, "get", f"{USERS}staff/{staff_id}/"), 404)
        self.assertEqual(self.data(self.call(self.blue_admin, "get", f"{USERS}staff/"))["totalCount"], 0)

    def test_society_path_and_filters(self):
        url = f"{SOCIETIES}{self.green.pk}/staff/"
        body = {"name": "Cleaner", "staff_type": "housekeeping"}
        self.data(self.call(self.admin, "post", url, body), 201)
        self.data(self.call(self.blue_admin, "post", url, body), 404)
        self.data(self.call(self.blue_admin, "get", url), 404)
        self.assertEqual(self.data(self.call(self.admin, "get", url))["totalCount"], 1)
        for value, count in (("false", 1), ("true", 0)):
            found = self.data(self.call(self.admin, "get", f"{url}?filter_key=hasLeft&filter_value={value}"))
            self.assertEqual(found["totalCount"], count)
        self.assertEqual(Staff.objects.count(), 1)
