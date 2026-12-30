import datetime as dt
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone

from smly.constants import Roles
from smly_apps.attendance.models import StaffAttendance, WorkerEntry, WorkerFlat
from smly_apps.maintenance.tests.test_maintenance import make_flats
from smly_apps.notifications.models import Notification
from smly_apps.organizations.tests.base import OrganizationTestCase
from smly_apps.payments.tests.test_payments import make_resident
from smly_apps.residents.models import Occupancy
from smly_apps.residents.occupancy import end
from smly_apps.staff.models import Staff
from smly_apps.testsupport.factories import access_token_for, make_member, make_user

BASE = "/api/v1/attendance/"
STAFF = f"{BASE}staff/"
WORKERS = f"{BASE}workers/"
PNG = b"\x89PNG\r\n\x1a\nface"


class AttendanceTestCase(OrganizationTestCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        override = override_settings(PRIVATE_MEDIA_ROOT=folder)
        override.enable()
        self.addCleanup(override.disable)
        self.switch(domestic_workers=True)
        self.flat, self.second = make_flats(self.green, ["101", "102"])
        self.resident = make_resident(self.green, self.flat, "9400000001")
        self.neighbour = make_resident(self.green, self.second, "9400000002", "tenant")

    def switch(self, **settings):
        self.green.settings = {**self.green.settings, **settings}
        self.green.save(update_fields=["settings"])

    def post(self, user, url, body=None, expected=201):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.call(user, "post", url, body or {})
        return self.data(response, expected)

    def add(self, user=None, flat=None, expected=201, **changes):
        body = {"flat_id": (flat or self.flat).pk, "name": "Sita", "phone": "9500000001", "kind": "maid", **changes}
        return self.post(user or self.resident, WORKERS, body, expected)

    def at(self, worker, action, user=None, expected=201, body=None):
        return self.post(user or self.guard, f"{WORKERS}{worker['workerId']}/{action}/", body, expected)

    def listed(self, user) -> list:
        return self.data(self.call(user, "get", WORKERS))["data"]


class WorkerTests(AttendanceTestCase):
    def test_one_profile_serves_several_flats_and_each_sees_its_own(self):
        first = self.add()
        second = self.add(self.neighbour, self.second, phone="+91 95000 00001", name="Someone Else")
        self.assertEqual(second["workerId"], first["workerId"])
        self.assertEqual(second["name"], "Sita")
        self.assertEqual([f["flatId"] for f in second["flats"]], [self.second.pk])
        self.assertEqual(len(self.listed(self.guard)[0]["flats"]), 2)
        self.add(expected=409)

    def test_a_resident_adds_only_to_their_own_flat(self):
        self.add(flat=self.second, expected=404)
        self.add(self.admin, self.second)
        self.add(self.guard, expected=404)

    def test_others_do_not_see_the_worker(self):
        row = self.add()
        self.assertEqual(self.listed(self.neighbour), [])
        outsider = make_user("9700000001")
        make_member(outsider, Roles.guard, self.blue)
        self.blue.settings = {"domestic_workers": True}
        self.blue.save(update_fields=["settings"])
        self.assertEqual(self.listed(outsider), [])
        self.at(row, "check-in", user=outsider, expected=404)

    def test_switched_off_refuses_and_keeps_history(self):
        row = self.add()
        self.at(row, "check-in")
        self.switch(domestic_workers=False)
        self.add(expected=409, phone="9500000002")
        self.at(row, "check-out", expected=409)
        self.data(self.call(self.resident, "get", WORKERS), 409)
        self.assertEqual(WorkerEntry.objects.count(), 1)

    def test_removing_ends_the_link_and_then_nobody_employs_them(self):
        row = self.add()
        url = f"{WORKERS}{row['workerId']}/?flat_id={self.flat.pk}"
        self.data(self.call(self.neighbour, "delete", url), 404)
        self.data(self.call(self.resident, "delete", url))
        self.assertEqual(self.listed(self.resident), [])
        self.at(row, "check-in", expected=409)
        self.assertTrue(WorkerFlat.objects.get().ended_at)

    def test_moving_out_ends_the_flats_workers(self):
        self.add()
        occupancy = Occupancy.objects.get(resident__user=self.resident)
        end(occupancy, timezone.localdate(), self.admin)
        self.assertFalse(WorkerFlat.objects.filter(ended_at__isnull=True).exists())

    def test_a_photo_is_added_once_and_read_through_a_link(self):
        row = self.add()
        url = f"{WORKERS}{row['workerId']}/photo/"

        def upload(user, expected):
            response = self.client_class().post(
                url, {"photo": SimpleUploadedFile("face.png", PNG)},
                HTTP_AUTHORIZATION=f"Bearer {access_token_for(user)}",
            )
            self.assertEqual(response.status_code, expected, response.content)

        upload(self.neighbour, 404)
        upload(self.resident, 201)
        upload(self.resident, 409)
        upload(self.admin, 201)
        link = self.data(self.call(self.guard, "get", url))["url"]
        self.assertEqual(b"".join(self.client.get(link).streaming_content), PNG)


class GateTests(AttendanceTestCase):
    def test_entry_notifies_only_the_employing_flat(self):
        row = self.add()
        self.at(row, "check-in")
        self.assertEqual(
            set(Notification.objects.filter(title="Domestic worker").values_list("user_id", flat=True)),
            {self.resident.pk},
        )
        self.at(row, "check-in", expected=409)
        self.assertIsNotNone(self.at(row, "check-out", expected=200)["outAt"])
        self.at(row, "check-out", expected=409)

    def test_only_the_guard_runs_the_gate(self):
        row = self.add()
        self.at(row, "check-in", user=self.admin, expected=403)
        self.at(row, "check-in", user=self.resident, expected=403)

    def test_a_society_block_stops_entry_and_only_an_admin_sets_it(self):
        row = self.add()
        self.at(row, "block", user=self.resident, expected=403)
        self.at(row, "block", user=self.admin, expected=200)
        self.at(row, "check-in", expected=409)
        self.at(row, "unblock", user=self.admin, expected=200)
        self.at(row, "check-in")

    def test_a_flat_block_holds_for_that_flat_only(self):
        row = self.add()
        self.add(self.neighbour, self.second)
        self.at(row, "block", user=self.resident, expected=200, body={"flat_id": self.flat.pk})
        self.at(row, "check-in")
        self.assertEqual(
            set(Notification.objects.filter(title="Domestic worker").values_list("user_id", flat=True)),
            {self.neighbour.pk},
        )
        self.at(row, "check-out", expected=200)
        self.at(row, "block", user=self.neighbour, expected=200, body={"flat_id": self.second.pk})
        self.at(row, "check-in", expected=409)

    def test_a_flat_sees_visits_only_since_it_took_the_worker_on(self):
        row = self.add(self.neighbour, self.second)
        self.at(row, "check-in")
        self.at(row, "check-out", expected=200)
        self.add()
        url = f"{WORKERS}{row['workerId']}/history/"
        self.assertEqual(self.data(self.call(self.resident, "get", url))["data"], [])
        self.assertEqual(len(self.data(self.call(self.neighbour, "get", url))["data"]), 1)
        self.assertEqual(len(self.data(self.call(self.admin, "get", url))["data"]), 1)
        self.data(self.call(self.guard, "get", url), 404)


class StaffAttendanceTests(AttendanceTestCase):
    def setUp(self):
        super().setUp()
        self.cleaner = self.staff("Sunil", "housekeeping")

    def staff(self, name, kind, **fields):
        return Staff.objects.create(
            society=self.green, name=name, staff_type=kind, joined_on=dt.date(2026, 1, 1), **fields
        )

    def test_mark_in_and_out(self):
        row = self.post(self.guard, STAFF, {"staff_id": self.cleaner.pk})
        self.post(self.admin, STAFF, {"staff_id": self.cleaner.pk}, 409)
        roster = self.data(self.call(self.guard, "get", f"{STAFF}roster/?society_id={self.green.pk}"))
        self.assertEqual([(p["name"], p["inside"]) for p in roster], [("Sunil", True)])
        url = f"{STAFF}{row['attendanceId']}/check-out/"
        self.assertIsNotNone(self.post(self.admin, url, expected=200)["outAt"])
        self.post(self.admin, url, expected=409)
        self.assertEqual(len(self.data(self.call(self.admin, "get", STAFF))["data"]), 1)

    def test_guards_and_leavers_are_not_marked(self):
        guard = self.staff("Ravi", "guard")
        left = self.staff("Gone", "other", left_on=dt.date(2026, 2, 1))
        self.post(self.guard, STAFF, {"staff_id": guard.pk}, 400)
        self.post(self.guard, STAFF, {"staff_id": left.pk}, 409)

    def test_wrong_role_and_other_society(self):
        self.post(self.resident, STAFF, {"staff_id": self.cleaner.pk}, 403)
        outsider = make_user("9700000001")
        make_member(outsider, Roles.society_admin, self.blue)
        self.post(outsider, STAFF, {"staff_id": self.cleaner.pk}, 404)

    def test_switched_off(self):
        self.switch(staff_attendance=False)
        self.post(self.guard, STAFF, {"staff_id": self.cleaner.pk}, 409)
        self.data(self.call(self.admin, "get", STAFF), 409)
        self.assertEqual(StaffAttendance.objects.count(), 0)

    def test_the_report_counts_staff_days(self):
        self.post(self.guard, STAFF, {"staff_id": self.cleaner.pk})
        today = StaffAttendance.objects.get().day
        url = f"/api/v1/reports/staff-attendance/?society_id={self.green.pk}&from_date={today}&to_date={today}"
        data = self.data(self.call(self.admin, "get", url))
        self.assertEqual([(r["name"], r["attendance"]) for r in data["data"]], [("Sunil", "present")])
        self.assertIn("staffDays", str(data["summary"]))

    def test_domestic_workers_are_off_by_default(self):
        self.green.settings = {}
        self.green.save(update_fields=["settings"])
        self.data(self.call(self.admin, "get", WORKERS), 409)
