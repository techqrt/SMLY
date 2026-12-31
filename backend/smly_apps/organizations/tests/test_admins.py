import re

from smly.constants import Roles
from smly_apps.access.models import Membership
from smly_apps.accounts.models import User
from smly_apps.audit.models import AuditLog
from smly_apps.organizations.tests.base import SOCIETIES, SUPER, OrganizationTestCase
from smly_apps.testsupport.sender import MemoryOtpSender

ADMINS = f"{SUPER}admins/"


class AdminTests(OrganizationTestCase):
    def assign(self, society, expected: int = 201, **body):
        body = {"society_id": society.pk, "name": "New Admin", "phone": "9100000077", **body}
        return self.data(self.call(self.rwp, "post", ADMINS, body), expected)

    def test_new_person_can_sign_in_by_otp_and_sees_only_that_society(self):
        MemoryOtpSender.outbox.clear()
        self.assign(self.blue)
        user = User.objects.get(phone="+919100000077")
        self.assertFalse(user.has_usable_password())
        sent = self.data(self.call(None, "post", "/api/v1/auth/send-otp/", {"phone": "9100000077"}))
        code = re.search(r"code is (\d+)", MemoryOtpSender.outbox[-1][1]).group(1)
        body = {"challenge_id": sent["challengeId"], "code": code}
        self.data(self.call(None, "post", "/api/v1/auth/verify-otp/", body))
        self.assertEqual(self.names(user, SOCIETIES), ["Society BLUE"])

    def test_existing_account_keeps_name_and_password(self):
        password = self.owner.password
        data = self.assign(self.green, phone="9100000003", name="Changed")
        self.owner.refresh_from_db()
        self.assertEqual((data["userId"], self.owner.name, self.owner.password), (self.owner.pk, "", password))

    def test_one_person_may_admin_two_societies(self):
        self.assign(self.blue, phone="9100000002")
        self.assertEqual(self.names(self.admin, SOCIETIES), ["Society BLUE", "Society GREEN"])

    def test_already_assigned_is_409(self):
        self.assign(self.green, expected=409, phone="9100000002")

    def test_remove_takes_effect_at_once_and_adding_again_reuses_the_row(self):
        url = f"{ADMINS}{self.admin_membership.pk}/"
        self.data(self.call(self.rwp, "delete", f"{url}?confirm=true"))
        self.data(self.call(self.admin, "get", f"{SOCIETIES}{self.green.pk}/"), 403)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.is_active)
        self.assertEqual(self.assign(self.green, phone="9100000002")["adminId"], self.admin_membership.pk)
        self.data(self.call(self.admin, "get", f"{SOCIETIES}{self.green.pk}/"))
        self.assertTrue(AuditLog.objects.filter(action="society_admin_removed").exists())

    def test_reactivate_with_patch(self):
        url = f"{ADMINS}{self.admin_membership.pk}/"
        self.data(self.call(self.rwp, "patch", url, {"is_active": False, "confirm": True}))
        self.assertTrue(self.data(self.call(self.rwp, "patch", url, {"is_active": True}))["isActive"])
        self.data(self.call(self.rwp, "patch", url, {}), 400)

    def test_deactivated_user_or_society_is_400_and_creates_nothing(self):
        self.blue.deactivate()
        self.assign(self.blue, expected=400)
        self.assertFalse(User.objects.filter(phone="+919100000077").exists())
        self.nobody.deactivate()
        self.assign(self.green, expected=400, phone="9100000005")

    def test_only_admin_assignments_are_reachable(self):
        owner_membership = Membership.objects.get(user=self.owner)
        for method in ("get", "patch", "delete"):
            url = f"{ADMINS}{owner_membership.pk}/"
            self.data(self.call(self.rwp, method, url, {"is_active": False}), 404)
        self.assertTrue(Membership.objects.get(pk=owner_membership.pk).is_active)

    def test_list_filters_match_exactly(self):
        self.assign(self.blue)
        url = f"{ADMINS}?filter_key=societyId&filter_value={self.blue.pk}"
        self.assertEqual(self.names(self.rwp, url), ["New Admin"])
        self.assertEqual(self.names(self.rwp, f"{ADMINS}?search_key=Green"), ["Green Admin"])
        self.assertEqual(len(self.names(self.rwp, f"{ADMINS}?sort_by=name")), 2)
        self.data(self.call(self.rwp, "get", f"{ADMINS}?filter_key=societyId&filter_value=abc"), 400)

    def test_input_is_validated(self):
        for body in ({}, {"society_id": self.green.pk, "name": "x"}, {"society_id": "a", "name": "x", "phone": "1"}):
            with self.subTest(body=body):
                self.data(self.call(self.rwp, "post", ADMINS, body), 400)
        self.assertEqual(Membership.objects.filter(role__code=Roles.society_admin).count(), 1)
