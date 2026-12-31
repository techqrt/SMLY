import datetime as dt
from unittest import mock

from django.utils import timezone

from smly.constants import Roles
from smly_apps.access.models import Membership
from smly_apps.audit.models import AuditLog
from smly_apps.directory.models import EmergencyContact
from smly_apps.maintenance.tests.test_maintenance import make_flats
from smly_apps.notifications.models import Notification
from smly_apps.organizations.tests.base import OrganizationTestCase
from smly_apps.payments.tests.test_payments import make_resident
from smly_apps.residents.models import Occupancy
from smly_apps.service_providers.models import ProviderService, ServiceCategory, ServiceProvider
from smly_apps.staff.models import Staff
from smly_apps.testsupport.factories import make_member, make_user

BASE = "/api/v1/directory/"
CONTACTS = f"{BASE}emergency-contacts/"
SOS = "/api/v1/notifications/sos/"


class DirectoryTestCase(OrganizationTestCase):
    def setUp(self):
        super().setUp()
        self.flat, self.second = make_flats(self.green, ["101", "102"])
        self.resident = make_resident(self.green, self.flat, "9400000001")
        self.family = make_resident(self.green, self.flat, "9400000003", "tenant")
        self.neighbour = make_resident(self.green, self.second, "9400000002", "tenant")

    def contact(self, user=None, expected=201, **changes):
        body = {"society_id": self.green.pk, "name": "Ambulance", "kind": "ambulance", "phone": "108", **changes}
        return self.data(self.call(user or self.admin, "post", CONTACTS, body), expected)


class ContactTests(DirectoryTestCase):
    def test_admin_adds_and_the_people_of_the_society_read(self):
        row = self.contact()
        for user in (self.admin, self.guard, self.resident):
            found = self.data(self.call(user, "get", CONTACTS))["data"]
            self.assertEqual([c["contactId"] for c in found], [row["contactId"]])
        self.assertTrue(AuditLog.objects.filter(action="emergency_contact_added").exists())

    def test_only_the_admin_writes(self):
        row = self.contact()
        for user in (self.guard, self.resident):
            self.contact(user=user, expected=403)
            self.data(self.call(user, "delete", f"{CONTACTS}{row['contactId']}/"), 403)

    def test_another_society_cannot_be_read_or_written(self):
        row = self.contact()
        outsider = make_user("9700000001")
        make_member(outsider, Roles.society_admin, self.blue)
        self.assertEqual(self.data(self.call(outsider, "get", CONTACTS))["data"], [])
        self.contact(user=outsider, expected=404)
        url = f"{CONTACTS}{row['contactId']}/"
        self.data(self.call(outsider, "patch", url, {"phone": "999"}), 404)
        self.data(self.call(outsider, "get", f"{BASE}?society_id={self.green.pk}"), 404)

    def test_a_removed_contact_is_kept_and_hidden_from_residents(self):
        row = self.contact()
        self.data(self.call(self.admin, "delete", f"{CONTACTS}{row['contactId']}/"))
        self.assertEqual(self.data(self.call(self.resident, "get", CONTACTS))["data"], [])
        self.assertFalse(self.data(self.call(self.admin, "get", CONTACTS))["data"][0]["isActive"])
        self.assertTrue(EmergencyContact.objects.filter(pk=row["contactId"]).exists())

    def test_admin_edits_a_number(self):
        row = self.contact()
        url = f"{CONTACTS}{row['contactId']}/"
        self.assertEqual(self.data(self.call(self.admin, "patch", url, {"phone": "102"}))["phone"], "102")
        self.assertTrue(AuditLog.objects.filter(action="emergency_contact_updated").exists())

    def test_a_phone_needs_digits(self):
        for phone in ("call me", "+++", "(((", "- - 1"):
            self.contact(expected=400, phone=phone)

    def test_the_same_contact_is_not_listed_twice(self):
        row = self.contact()
        self.contact(expected=409, name="ambulance")
        other = self.contact(name="Police", kind="police", phone="108")
        url = f"{CONTACTS}{other['contactId']}/"
        self.data(self.call(self.admin, "patch", url, {"name": "Ambulance"}), 409)
        self.data(self.call(self.admin, "delete", f"{CONTACTS}{row['contactId']}/"))
        self.contact()
        self.data(self.call(self.admin, "patch", f"{CONTACTS}{row['contactId']}/", {"is_active": True}), 409)


class DirectoryTests(DirectoryTestCase):
    def test_shows_numbers_and_current_staff_but_no_residents(self):
        self.contact()
        Staff.objects.create(
            society=self.green, name="Sunil", phone="9500000001", staff_type="maintenance",
            joined_on=dt.date(2026, 1, 1),
        )
        Staff.objects.create(
            society=self.green, name="Gone", staff_type="other", joined_on=dt.date(2025, 1, 1),
            left_on=dt.date(2026, 1, 1),
        )
        data = self.data(self.call(self.resident, "get", f"{BASE}?society_id={self.green.pk}"))
        self.assertEqual([s["name"] for s in data["staff"]], ["Sunil"])
        self.assertEqual([c["phone"] for c in data["emergencyContacts"]], ["108"])
        self.assertEqual(data["providers"], [])
        self.assertNotIn("9400000002", str(data))

    def test_shows_active_providers_and_their_active_services(self):
        category = ServiceCategory.objects.create(society=self.green, name="Plumbing")
        provider = ServiceProvider.objects.create(
            society=self.green, business_name="Pipes", contact_person="Asha", phone="9500000002",
            user=make_user("9500000002"),
        )
        ServiceProvider.objects.create(
            society=self.green, business_name="Closed", contact_person="Om", phone="9500000003",
            user=make_user("9500000003"), is_active=False,
        )
        for name, active in (("Leak repair", True), ("Old offer", False)):
            ProviderService.objects.create(
                society=self.green, provider=provider, category=category, name=name, is_active=active
            )
        data = self.data(self.call(self.guard, "get", f"{BASE}?society_id={self.green.pk}"))
        self.assertEqual(
            data["providers"],
            [{"providerId": provider.pk, "businessName": "Pipes", "phone": "9500000002",
              "services": ["Leak repair"]}],
        )

    def test_a_resident_who_left_no_longer_reads(self):
        Occupancy.objects.filter(resident__user=self.neighbour).update(end_date=timezone.localdate())
        self.data(self.call(self.neighbour, "get", f"{BASE}?society_id={self.green.pk}"), 404)


class SosTests(DirectoryTestCase):
    def test_says_when_no_guard_was_reached(self):
        self.assertEqual(self.sos(self.resident)["guardsTold"], 1)
        Membership.objects.filter(society=self.green, role__code=Roles.guard).update(is_active=False)
        with self.captureOnCommitCallbacks(execute=True):
            response = self.call(self.neighbour, "post", SOS, {"flat_id": self.second.pk})
        self.assertEqual(response.json()["data"]["guardsTold"], 0)
        self.assertIn("No guard", response.json()["message"])

    def sos(self, user, flat=None, expected=201, **changes):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.call(user, "post", SOS, {"flat_id": (flat or self.flat).pk, **changes})
        return self.data(response, expected)

    def told(self) -> set:
        return set(Notification.objects.filter(title__startswith="SOS").values_list("user_id", flat=True))

    def test_guards_admins_and_the_household_are_told(self):
        answer = self.sos(self.resident, note="Gas smell")
        self.assertEqual(self.told(), {self.guard.pk, self.admin.pk, self.family.pk})
        self.assertEqual(answer["told"], 3)
        row = Notification.objects.filter(user_id=self.guard.pk).get()
        self.assertIn("101", row.body)
        self.assertIn("Gas smell", row.body)

    def test_only_for_a_flat_one_lives_in(self):
        self.sos(self.neighbour, expected=404)
        Occupancy.objects.filter(resident__user=self.resident).update(lives_here=False)
        self.sos(self.resident, expected=404)
        self.sos(self.guard, expected=404)
        self.assertEqual(self.told(), set())

    def test_once_a_minute_for_each_flat(self):
        self.sos(self.resident)
        self.sos(self.family, expected=429)
        self.sos(self.neighbour, flat=self.second)
        later = timezone.now() + dt.timedelta(seconds=61)
        with mock.patch("smly_apps.notifications.sos.timezone.now", return_value=later):
            self.sos(self.resident)
