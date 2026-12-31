"""The checks added after the M02 break tests."""
from smly_apps.access.models import Membership
from smly_apps.accounts.models import User
from smly_apps.maintenance.models import Bill
from smly_apps.organizations.tests.base import SOCIETIES, SUPER, OrganizationTestCase
from smly_apps.testsupport.sender import MemoryOtpSender

ADMINS = f"{SUPER}admins/"


class NewAdminNoticeTests(OrganizationTestCase):
    def setUp(self):
        super().setUp()
        MemoryOtpSender.outbox.clear()

    def test_told_when_appointed_and_when_reactivated(self):
        body = {"society_id": self.blue.pk, "name": "New", "phone": "9100000077"}
        added = self.data(self.call(self.rwp, "post", ADMINS, body), 201)
        self.assertEqual([to for to, _ in MemoryOtpSender.outbox], ["+919100000077"])
        self.assertIn("Society Admin role for Society BLUE", MemoryOtpSender.outbox[0][1])
        url = f"{ADMINS}{added['adminId']}/"
        self.data(self.call(self.rwp, "delete", f"{url}?confirm=true"))
        self.data(self.call(self.rwp, "patch", url, {"is_active": True}))
        self.data(self.call(self.rwp, "patch", url, {"is_active": True}))
        self.assertEqual(len(MemoryOtpSender.outbox), 2)


class LastAdminTests(OrganizationTestCase):
    def test_last_admin_needs_a_confirmation(self):
        url = f"{ADMINS}{self.admin_membership.pk}/"
        self.data(self.call(self.rwp, "delete", url), 409)
        self.data(self.call(self.rwp, "patch", url, {"is_active": False}), 409)
        body = {"society_id": self.green.pk, "name": "Second", "phone": "9100000078"}
        second = self.data(self.call(self.rwp, "post", ADMINS, body), 201)
        self.data(self.call(self.rwp, "delete", url))
        self.data(self.call(self.rwp, "delete", f"{ADMINS}{second['adminId']}/"), 409)
        self.assertEqual(Membership.objects.filter(society=self.green, role__code="society_admin", is_active=True).count(), 1)


class OpenMoneyTests(OrganizationTestCase):
    def add_bill(self):
        from smly_apps.finance.models import Fund
        from smly_apps.units.models import Building, Flat, Floor

        building = Building.objects.create(society=self.green, name="A")
        floor = Floor.objects.create(society=self.green, building=building, number=1)
        flat = Flat.objects.create(society=self.green, building=building, floor=floor, number="101")
        fund = Fund.objects.create(society=self.green, name="Main", fund_type="maintenance")
        return Bill.objects.create(
            society=self.green, flat=flat, fund=fund, number=1, period="2026-12-01",
            issue_date="2026-12-01", due_date="2026-12-10", charges_total=500,
        )

    def test_unpaid_money_needs_a_confirmation_on_both_routes(self):
        self.add_bill()
        url = f"{SOCIETIES}{self.green.pk}/"
        refused = self.call(self.rwp, "delete", url)
        self.data(refused, 409)
        self.assertIn("unpaid bills: 1", refused.json()["error"][0])
        self.data(self.call(self.rwp, "patch", url, {"is_active": False}), 409)
        self.green.refresh_from_db()
        self.assertTrue(self.green.is_active)
        self.data(self.call(self.rwp, "delete", f"{url}?confirm=true"))
        self.green.refresh_from_db()
        self.assertFalse(self.green.is_active)
        self.data(self.call(self.rwp, "patch", url, {"is_active": True}))


class SettingsGuardTests(OrganizationTestCase):
    def test_only_real_currencies(self):
        url = f"{SOCIETIES}{self.green.pk}/settings/"
        for code in ("ZZZ", "XXX", "XAU"):
            self.data(self.call(self.admin, "patch", url, {"currency": code}), 400)
        self.data(self.call(self.admin, "patch", url, {"currency": "AED"}))

    def test_reset_follows_the_organization_again(self):
        url = f"{SOCIETIES}{self.green.pk}/settings/"
        organization = f"{SUPER}settings/"
        self.data(self.call(self.admin, "patch", url, {"timezone": "Asia/Dubai"}))
        self.data(self.call(self.rwp, "patch", organization, {"timezone": "Europe/London"}))
        self.assertEqual(self.data(self.call(self.admin, "get", url))["timezone"], "Asia/Dubai")
        self.assertEqual(self.data(self.call(self.admin, "patch", url, {"reset": ["timezone"]}))["timezone"], "Europe/London")
        self.green.refresh_from_db()
        self.assertNotIn("timezone", self.green.settings)
        for body in ({"reset": ["nope"]}, {"reset": []}, {"reset": ["timezone"], "timezone": "Asia/Dubai"}):
            self.data(self.call(self.admin, "patch", url, body), 400)


class NameTests(OrganizationTestCase):
    def test_same_name_only_in_another_city(self):
        new = {"name": "Lake View", "code": "LV1", "city": "Pune"}
        self.data(self.call(self.rwp, "post", SOCIETIES, new), 201)
        self.data(self.call(self.rwp, "post", SOCIETIES, {**new, "code": "LV2", "name": " lake view ", "city": "PUNE"}), 409)
        other = self.data(self.call(self.rwp, "post", SOCIETIES, {**new, "code": "LV3", "city": "Mumbai"}), 201)
        url = f"{SOCIETIES}{other['societyId']}/"
        self.data(self.call(self.rwp, "patch", url, {"city": "Pune"}), 409)
        self.data(self.call(self.rwp, "patch", url, {"name": "LAKE VIEW"}))


class StaleSaveTests(OrganizationTestCase):
    def test_an_old_copy_cannot_overwrite_a_newer_save(self):
        society = f"{SOCIETIES}{self.green.pk}/"
        organization = f"{SUPER}organizations/{self.organization.pk}/"
        for url, body in (
            (society, {"address": "1 Road"}),
            (f"{society}settings/", {"reminder_days_before": 4}),
            (organization, {"address": "HQ"}),
            (f"{SUPER}settings/", {"reminder_repeat_days": 9}),
        ):
            with self.subTest(url=url):
                seen = self.data(self.call(self.rwp, "get", url))["updatedAt"]
                self.data(self.call(self.rwp, "patch", url, {**body, "updated_at": seen}))
                self.data(self.call(self.rwp, "patch", url, {**body, "updated_at": seen}), 409)
                self.data(self.call(self.rwp, "patch", url, body))
                self.data(self.call(self.rwp, "patch", url, {"updated_at": seen}), 400)
