"""The safeguards added after the M05 break tests."""
import datetime as dt

from django.utils import timezone

from smly.constants import Roles
from smly_apps.accounts.notices import RESIDENT_MESSAGES_PER_DAY
from smly_apps.audit.models import AuditLog
from smly_apps.finance.models import Fund
from smly_apps.maintenance.models import Bill
from smly_apps.residents.models import Occupancy
from smly_apps.residents.tests.base import UNITS, USERS, ResidentTestCase
from smly_apps.security.models import Gate, GuardShift
from smly_apps.service_providers.models import ServiceProvider
from smly_apps.staff.models import Staff
from smly_apps.testsupport.factories import make_member, make_user
from smly_apps.testsupport.sender import MemoryOtpSender
from smly_apps.visitors.access import resident_visits
from smly_apps.visitors.models import Visit


class SafeguardTestCase(ResidentTestCase):
    def setUp(self):
        super().setUp()
        MemoryOtpSender.outbox.clear()

    def messaged(self) -> list:
        return [to for to, _ in MemoryOtpSender.outbox]

    def hire(self, phone: str) -> dict:
        body = {"society_id": self.green.pk, "name": "Worker", "staff_type": "guard", "phone": phone}
        return self.data(self.call(self.admin, "post", f"{USERS}staff/", body), 201)


class MessageTests(SafeguardTestCase):
    def test_a_directly_added_number_is_told(self):
        self.add("9200000001")
        self.hire("9300000001")
        self.assertEqual(self.messaged(), ["+919200000001", "+919300000001"])
        self.assertIn("the owner of a flat", MemoryOtpSender.outbox[0][1])

    def test_a_resident_has_a_daily_limit(self):
        resident = self.add("9200000001")["residentId"]
        me = self.user_of("9200000001")
        for number in range(RESIDENT_MESSAGES_PER_DAY):
            self.family(resident, f"92000001{number:02d}", me)
        self.family(resident, "9200000199", me, expected=429)
        self.family(resident, "9200000199")


class OwnerElsewhereTests(SafeguardTestCase):
    def test_family_access_ends_and_the_start_date_can_be_corrected(self):
        resident = self.add("9200000001", start_date="2026-02-01")["residentId"]
        self.family(resident, "9200000002")
        url = f"{USERS}residents/{resident}/"
        self.data(self.call(self.admin, "patch", url, {"lives_here": False}), 400)
        self.data(self.call(self.admin, "patch", url, {"flat_id": self.flat.pk, "start_date": "2999-01-01"}), 400)
        self.data(self.call(self.admin, "patch", url, {"flat_id": self.flat.pk, "start_date": "2026-03-01"}))
        self.assertEqual(
            set(Occupancy.objects.values_list("start_date", flat=True)),
            {dt.date(2026, 3, 1), Occupancy.objects.get(relation="family").start_date},
        )
        self.data(self.call(self.admin, "patch", url, {"flat_id": self.flat.pk, "lives_here": False}))
        self.assertEqual(self.roles("9200000002"), [])
        self.assertEqual(self.roles("9200000001"), [Roles.owner])
        self.assertFalse(Occupancy.objects.get(relation="owner").lives_here)

    def test_a_tenant_cannot_live_elsewhere(self):
        resident = self.add("9200000001", relation="tenant")["residentId"]
        body = {"flat_id": self.flat.pk, "lives_here": False}
        self.data(self.call(self.admin, "patch", f"{USERS}residents/{resident}/", body), 400)


class UnpaidBillTests(SafeguardTestCase):
    def test_leaving_with_unpaid_bills_needs_confirm(self):
        resident = self.add("9200000001", start_date="2026-01-01")["residentId"]
        today = timezone.localdate()
        Bill.objects.create(
            society=self.green, number=1, flat=self.flat, fund=Fund.objects.create(society=self.green, name="Main"),
            period=today.replace(day=1), issue_date=today, due_date=today, charges_total=100,
        )
        url = f"{USERS}residents/{resident}/"
        body = {"flat_id": self.flat.pk}
        self.data(self.call(self.admin, "post", f"{url}leave-flat/", body), 409)
        self.data(self.call(self.admin, "delete", url), 409)
        self.assertEqual(self.current(), 1)
        self.data(self.call(self.admin, "post", f"{url}leave-flat/", {**body, "confirm": True}))
        self.assertEqual(self.current(), 0)


class SameDayTests(SafeguardTestCase):
    def test_a_new_tenant_does_not_see_earlier_visits_of_that_day(self):
        earlier = Visit.objects.create(society=self.green, flat=self.flat, name="Old guest", registered_by=self.admin)
        self.add("9200000001", relation="tenant")
        later = Visit.objects.create(society=self.green, flat=self.flat, name="New guest", registered_by=self.admin)
        mine = Occupancy.objects.filter(resident__user=self.user_of("9200000001"))
        seen = list(Visit.objects.filter(resident_visits(mine)))
        self.assertEqual(seen, [later])
        self.assertNotIn(earlier, seen)


class DeactivationTests(SafeguardTestCase):
    def test_a_guard_needs_confirm_and_leaves_properly(self):
        staff = self.hire("9300000001")
        url = f"{USERS}{staff['userId']}/"
        self.data(self.call(self.rwp, "delete", url), 409)
        self.assertIsNone(Staff.objects.get(pk=staff["staffId"]).left_on)
        self.data(self.call(self.rwp, "delete", f"{url}?confirm=true"))
        self.assertIsNotNone(Staff.objects.get(pk=staff["staffId"]).left_on)

    def test_a_provider_is_ended(self):
        person = make_user("9400000001")
        provider = ServiceProvider.objects.create(
            organization=self.green.organization, society=self.green, business_name="Fix",
            contact_person="Fixer", phone=person.phone, user=person,
        )
        self.data(self.call(self.rwp, "patch", f"{USERS}{person.pk}/", {"is_active": False}), 409)
        self.data(self.call(self.rwp, "patch", f"{USERS}{person.pk}/", {"is_active": False, "confirm": True}))
        provider.refresh_from_db()
        self.assertFalse(provider.is_active)

    def test_the_only_admin_needs_confirm(self):
        url = f"{USERS}{self.admin.pk}/"
        body = self.call(self.rwp, "delete", url)
        self.assertEqual(body.status_code, 409)
        self.assertIn("only admin", str(body.json()))
        make_member(make_user("9100000055"), Roles.society_admin, self.green)
        self.data(self.call(self.rwp, "delete", url))


class OpenShiftTests(SafeguardTestCase):
    def test_removal_closes_an_open_shift(self):
        staff = self.hire("9300000001")
        now = timezone.now()
        shift = GuardShift.objects.create(
            society=self.green, staff_id=staff["staffId"], created_by=self.admin,
            gate=Gate.objects.create(society=self.green, name="Main"), starts_at=now - dt.timedelta(hours=1),
            ends_at=now + dt.timedelta(hours=7), checked_in_at=now - dt.timedelta(minutes=30),
        )
        self.data(self.call(self.admin, "delete", f"{USERS}staff/{staff['staffId']}/"))
        shift.refresh_from_db()
        self.assertIsNotNone(shift.checked_out_at)
        self.assertTrue(AuditLog.objects.filter(action="shift_closed_on_removal").exists())
