import datetime as dt
import shutil
import tempfile
import threading

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from smly.constants import Roles
from smly_apps.access.models import Membership
from smly_apps.accounts.models import User
from smly_apps.audit.models import AuditLog
from smly_apps.organizations.dates import zone_of
from smly_apps.organizations.tests.base import OrganizationTestCase
from smly_apps.security.models import Gate, GuardShift
from smly_apps.security.views.shifts import _period
from smly_apps.staff.models import Staff
from smly_apps.testsupport.factories import access_token_for, make_member, make_society, make_user

BASE = "/api/v1/security/"
PNG = b"\x89PNG\r\n\x1a\nface"


def client_for(user) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token_for(user)}")
    return client


class SecurityTestCase(OrganizationTestCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        override = override_settings(PRIVATE_MEDIA_ROOT=folder)
        override.enable()
        self.addCleanup(override.disable)
        self.ravi, self.ravi_user = self.hire("9600000001", "Ravi")
        self.sam, self.sam_user = self.hire("9600000002", "Sam")
        self.gate = self.post("gates/", {"society_id": self.green.pk, "name": "Main"})

    def hire(self, phone, name, society=None):
        body = {"society_id": (society or self.green).pk, "name": name, "phone": phone}
        guard = self.post("guards/", body, user=self.rwp)
        return guard, User.objects.get(pk=guard["userId"])

    def post(self, path, body=None, user=None, expected=201):
        return self.data(self.call(user or self.admin, "post", BASE + path, body or {}), expected)

    def get(self, path, user=None, expected=200):
        return self.data(self.call(user or self.admin, "get", BASE + path), expected)

    def patch(self, path, body, user=None, expected=200):
        return self.data(self.call(user or self.admin, "patch", BASE + path, body), expected)

    def delete(self, path, user=None, expected=200):
        return self.data(self.call(user or self.admin, "delete", BASE + path), expected)

    def upload(self, path, field, content=PNG, user=None, expected=200, name="face.png"):
        client = client_for(user or self.ravi_user)
        body = {field: SimpleUploadedFile(name, content)} if content is not None else {}
        return self.data(client.post(BASE + path, body, format="multipart"), expected)

    def shift(self, guard=None, expected=201, days=1, user=None, **changes):
        body = {
            "guard_id": (guard or self.ravi)["staffId"], "gate_id": self.gate["gateId"],
            "date": str((timezone.now() + dt.timedelta(days=days)).date()),
            "start_time": "09:00", "end_time": "17:00", **changes,
        }
        data = self.post("shifts/", body, user=user, expected=expected)
        return data["shifts"][0] if expected == 201 else data

    def running(self, guard=None, started=10) -> dict:
        """A shift already on, put in place directly because the API takes wall clock times."""
        shift = self.shift(guard, days=5 if guard is None else 6)
        now = timezone.now()
        GuardShift.objects.filter(pk=shift["shiftId"]).update(
            starts_at=now - dt.timedelta(minutes=started), ends_at=now + dt.timedelta(hours=4)
        )
        return shift

    def check_in(self, shift, user=None, content=PNG, expected=200):
        return self.upload(f"shifts/{shift['shiftId']}/check-in/", "photo", content, user, expected)

    def incident(self, user=None, expected=201, **changes):
        body = {
            "society_id": self.green.pk, "kind": "suspicious", "title": "Stranger",
            "description": "At the wall", **changes,
        }
        return self.post("incidents/", body, user=user or self.ravi_user, expected=expected)


class GuardTests(SecurityTestCase):
    def test_same_records_as_staff(self):
        self.assertEqual(self.get("guards/")["totalCount"], 2)
        self.assertEqual(self.ravi["staffType"], "guard")
        cook = self.data(self.call(self.admin, "post", "/api/v1/users/staff/", {
            "society_id": self.green.pk, "name": "Cook", "staff_type": "housekeeping",
        }), 201)
        self.get(f"guards/{cook['staffId']}/", expected=404)
        url = f"guards/{self.ravi['staffId']}/"
        self.assertEqual(self.patch(url, {"name": "Ravi K"})["name"], "Ravi K")
        self.delete(url)
        self.assertFalse(Membership.objects.filter(user=self.ravi_user, is_active=True).exists())
        self.get("gates/", self.ravi_user, 403)

    def test_leaving_cancels_what_is_ahead_by_either_door(self):
        first, second = self.shift(), self.shift(self.sam)
        self.delete(f"guards/{self.ravi['staffId']}/")
        self.data(self.call(self.admin, "delete", f"/api/v1/users/staff/{self.sam['staffId']}/"))
        for shift in (first, second):
            self.assertEqual(self.get(f"shifts/{shift['shiftId']}/")["status"], "cancelled")
        self.shift(expected=409)

    def test_who_may_do_what(self):
        for user in (self.owner, self.nobody):
            for path in ("gates/", "shifts/", "incidents/", "handover-reports/", "dashboard/", "guards/",
                         "attendance/", "activity-logs/"):
                self.get(path, user, 403)
            self.incident(user=user, expected=403)
        guard = self.ravi_user
        for path in ("guards/", "activity-logs/"):
            self.get(path, guard, 403)
        self.post("gates/", {"society_id": self.green.pk, "name": "x"}, guard, 403)
        self.shift(user=guard, expected=403)
        shift = self.shift()
        self.patch(f"shifts/{shift['shiftId']}/", {"cancelled": True}, guard, 403)
        self.check_in(shift, user=self.admin, expected=403)

    def test_another_societys_things_are_not_there(self):
        shift, incident = self.shift(), self.incident()
        other = make_user("9100000009")
        make_member(other, Roles.society_admin, self.blue)
        for path in (f"shifts/{shift['shiftId']}/", f"incidents/{incident['incidentId']}/",
                     f"guards/{self.ravi['staffId']}/"):
            self.get(path, other, 404)
        self.shift(user=other, expected=404)
        self.patch(f"gates/{self.gate['gateId']}/", {"name": "x"}, other, 404)
        self.incident(user=other, expected=404)
        self.assertEqual(self.get("shifts/", other)["totalCount"], 0)
        theirs = self.post("gates/", {"society_id": self.blue.pk, "name": "B"}, other)
        self.shift(expected=404, gate_id=theirs["gateId"])
        self.incident(gate_id=theirs["gateId"], expected=404)


class ShiftTests(SecurityTestCase):
    def test_times_are_local_and_may_cross_midnight(self):
        starts, ends = _period(self.green, dt.date(2030, 1, 1), dt.time(22), dt.time(6))
        self.assertEqual(ends - starts, dt.timedelta(hours=8))
        self.assertEqual((ends.date(), starts.utcoffset()), (dt.date(2030, 1, 2), dt.timedelta(hours=5, minutes=30)))

    def test_overlaps_and_repeats(self):
        first = str((timezone.now() + dt.timedelta(days=1)).date())
        third = str((timezone.now() + dt.timedelta(days=3)).date())
        self.shift(days=3)
        self.shift(date=first, repeat_until=third, expected=409)
        self.assertEqual(GuardShift.objects.count(), 1)
        self.shift(self.sam, date=first, repeat_until=third)
        self.assertEqual(GuardShift.objects.count(), 4)
        self.shift(start_time="17:00", end_time="23:00", days=3)
        self.shift(start_time="16:00", end_time="18:00", days=3, expected=409)
        far = str((timezone.now() + dt.timedelta(days=60)).date())
        self.shift(repeat_until=far, expected=400)
        self.shift(days=-2, expected=400)

    def test_change_and_cancel(self):
        shift = self.shift()
        url = f"shifts/{shift['shiftId']}/"
        moved = self.patch(url, {"guard_id": self.sam["staffId"], "end_time": "18:00"})
        self.assertEqual((moved["guardName"], moved["startsAt"]), ("Sam", shift["startsAt"]))
        self.patch(url, {}, expected=400)
        self.patch(url, {"date": str((timezone.now() - dt.timedelta(days=2)).date())}, expected=400)
        self.assertEqual(self.patch(url, {"cancelled": True})["status"], "cancelled")
        self.patch(url, {"end_time": "19:00"}, expected=409)
        self.shift(self.sam)

    def test_gate_with_shifts_ahead_stays(self):
        shift = self.shift()
        url = f"gates/{self.gate['gateId']}/"
        self.delete(url, expected=409)
        self.patch(f"shifts/{shift['shiftId']}/", {"cancelled": True})
        self.assertFalse(self.delete(url)["isActive"])
        self.shift(expected=409)
        self.post("gates/", {"society_id": self.green.pk, "name": "MAIN"}, expected=409)

    def test_a_guard_sees_only_their_own(self):
        mine, theirs = self.shift(), self.shift(self.sam)
        rows = self.get("shifts/", self.ravi_user)["data"]
        self.assertEqual([r["shiftId"] for r in rows], [mine["shiftId"]])
        self.get(f"shifts/{theirs['shiftId']}/", self.ravi_user, 404)
        self.assertEqual(self.get("shifts/")["totalCount"], 2)


class AttendanceTests(SecurityTestCase):
    def test_check_in_needs_a_selfie_and_works_once(self):
        shift = self.running()
        self.check_in(shift, content=None, expected=400)
        self.check_in(shift, content=b"%PDF-1.4", expected=400)
        self.check_in(shift, content=PNG + b"0" * (5 * 1024 * 1024), expected=400)
        self.check_in(shift, user=self.sam_user, expected=404)
        self.post(f"shifts/{shift['shiftId']}/check-out/", user=self.ravi_user, expected=409)
        done = self.check_in(shift)
        self.assertEqual((done["status"], done["late"], done["hasPhoto"]), ("on_duty", True, True))
        self.check_in(shift, expected=409)
        self.patch(f"shifts/{shift['shiftId']}/", {"gate_id": self.gate["gateId"]}, expected=409)
        url = f"shifts/{shift['shiftId']}/check-out/"
        self.assertEqual(self.post(url, user=self.ravi_user, expected=200)["status"], "completed")
        self.post(url, user=self.ravi_user, expected=409)
        self.assertEqual(self.get("attendance/", self.ravi_user)["totalCount"], 1)
        stored = GuardShift.objects.get().check_in_photo.name
        self.assertRegex(stored, rf"^checkins/{self.green.pk}/[0-9a-f]{{32}}\.png$")

    def test_only_around_the_shift(self):
        early = self.shift()
        self.check_in(early, expected=409)
        over = self.running()
        now = timezone.now()
        GuardShift.objects.filter(pk=over["shiftId"]).update(
            starts_at=now - dt.timedelta(hours=5), ends_at=now - dt.timedelta(hours=1)
        )
        self.check_in(over, expected=409)
        self.assertEqual(self.get(f"shifts/{over['shiftId']}/")["status"], "missed")

    def test_selfie_is_private(self):
        shift = self.running()
        self.check_in(shift)
        path = f"shifts/{shift['shiftId']}/photo/"
        self.get(path, self.sam_user, 404)
        self.get(path, self.owner, 403)
        url = self.get(path, self.ravi_user)["url"]
        link = self.get(path)["url"]
        response = APIClient().get(link)
        self.assertEqual((response.status_code, b"".join(response.streaming_content)), (200, PNG))
        self.assertEqual(response["Content-Type"], "image/png")
        self.delete(f"guards/{self.ravi['staffId']}/")
        self.assertEqual(APIClient().get(url).status_code, 404)

    def test_an_admin_corrects_with_a_reason(self):
        shift = self.running(started=60)
        url = f"shifts/{shift['shiftId']}/"
        at = (timezone.now() - dt.timedelta(minutes=50)).isoformat()
        self.patch(url, {"checked_in_at": at}, expected=400)
        self.patch(url, {"checked_out_at": at, "reason": "x"}, expected=400)
        later = (timezone.now() + dt.timedelta(hours=1)).isoformat()
        self.patch(url, {"checked_in_at": later, "reason": "x"}, expected=400)
        fixed = self.patch(url, {"checked_in_at": at, "reason": "Phone was dead"})
        self.assertEqual((fixed["correctionReason"], fixed["hasPhoto"]), ("Phone was dead", False))
        entry = AuditLog.objects.filter(action="shift_updated").first()
        self.assertEqual(entry.old_values["checked_in_at"], None)


class IncidentTests(SecurityTestCase):
    def test_report_photo_resolve(self):
        row = self.incident(gate_id=self.gate["gateId"])
        url = f"incidents/{row['incidentId']}/"
        self.assertEqual((row["number"], row["reportedBy"], row["status"]), (1, "Ravi", "open"))
        self.incident(occurred_at=(timezone.now() + dt.timedelta(hours=1)).isoformat(), expected=400)
        self.patch(url, {"title": "x"}, self.ravi_user, 403)
        self.assertEqual(self.patch(url, {"title": "Two strangers", "gate_id": None})["gateId"], None)
        self.upload(url + "photos/", "file", b"%PDF-1.4", expected=400)
        photo = self.upload(url + "photos/", "file", expected=201)
        for _ in range(4):
            self.upload(url + "photos/", "file", expected=201)
        self.upload(url + "photos/", "file", expected=409)
        link = self.get(f"{url}photos/{photo['photoId']}/", self.sam_user)["url"]
        self.assertEqual(APIClient().get(link).status_code, 200)
        self.assertEqual(APIClient().get(link[:-2] + "x/").status_code, 400)
        self.post(url + "resolve/", {"resolution": "Gone"}, self.ravi_user, 403)
        done = self.post(url + "resolve/", {"resolution": "Police told"}, expected=200)
        self.assertEqual((done["status"], done["resolvedBy"], len(done["photos"])), ("resolved", "Green Admin", 5))
        self.post(url + "resolve/", {"resolution": "again"}, expected=409)
        self.patch(url, {"title": "y"}, expected=409)
        self.upload(url + "photos/", "file", expected=409)


class HandoverTests(SecurityTestCase):
    def test_passed_on_and_acknowledged(self):
        incident = self.incident()
        shift = self.running()
        body = {"shift_id": shift["shiftId"], "notes": "Keys in drawer"}
        self.post("handover-reports/", body, self.ravi_user, 409)
        self.check_in(shift)
        self.post("handover-reports/", body, self.sam_user, 404)
        report = self.post("handover-reports/", body, self.ravi_user)
        self.assertEqual(report["openIncidents"][0]["incidentId"], incident["incidentId"])
        self.post("handover-reports/", body, self.ravi_user, 409)
        board = self.get("dashboard/", self.sam_user)["societies"][0]
        self.assertEqual((board["unacknowledgedHandovers"], board["openIncidents"]), (1, 1))
        self.assertNotIn("onDuty", board)
        url = f"handover-reports/{report['handoverId']}/acknowledge/"
        self.post(url, user=self.ravi_user, expected=409)
        self.post(url, user=self.admin, expected=403)
        self.assertEqual(self.post(url, user=self.sam_user, expected=200)["acknowledgedBy"], "Sam")
        self.post(url, user=self.sam_user, expected=409)

    def test_dashboard_and_activity(self):
        shift = self.running()
        board = self.get("dashboard/")["societies"][0]
        self.assertEqual([r["shiftId"] for r in board["notCheckedIn"]], [shift["shiftId"]])
        self.check_in(shift)
        board = self.get("dashboard/")["societies"][0]
        self.assertEqual((len(board["onDuty"]), board["notCheckedIn"]), (1, []))
        mine = self.get("dashboard/", self.ravi_user)["societies"][0]
        self.assertEqual(mine["myShift"]["shiftId"], shift["shiftId"])
        self.get(f"dashboard/?society_id={self.blue.pk}", expected=404)
        rows = self.get("activity-logs/")["data"]
        self.assertEqual([r["action"] for r in rows], ["shift_check_in"])
        self.assertEqual(set(rows[0]), {"activityId", "societyId", "userId", "userName", "action", "entity",
                                        "entityId", "createdAt"})


class BreakTestFixes(SecurityTestCase):
    def move(self, shift, ends_ago=None, **fields):
        if ends_ago is not None:
            end = timezone.now() - dt.timedelta(hours=ends_ago)
            fields.update(starts_at=end - dt.timedelta(hours=8), ends_at=end)
        GuardShift.objects.filter(pk=shift["shiftId"]).update(**fields)

    def report(self, user=None, expected=201, key="", **changes):
        body = {"society_id": self.green.pk, "kind": "security", "title": "Fence", "description": "Broken", **changes}
        client = client_for(user or self.ravi_user)
        headers = {"HTTP_IDEMPOTENCY_KEY": key} if key else {}
        return self.data(client.post(BASE + "incidents/", body, format="json", **headers), expected)

    def test_a_reused_phone_gets_neither_the_old_shifts_nor_the_old_session(self):
        self.shift()
        old = client_for(self.ravi_user)
        self.delete(f"guards/{self.ravi['staffId']}/")
        _, again = self.hire("9600000001", "Ravi Two")
        self.assertEqual(old.get(BASE + "shifts/").status_code, 401)
        self.assertEqual(self.get("shifts/", user=again)["data"], [])

    def test_an_ended_shift_cannot_be_moved(self):
        shift = self.shift()
        self.move(shift, ends_ago=1)
        later = str((timezone.now() + dt.timedelta(days=7)).date())
        self.patch(f"shifts/{shift['shiftId']}/", {"date": later}, expected=409)

    def test_check_out_closes_four_hours_after_the_end(self):
        shift = self.shift()
        self.move(shift, ends_ago=3, checked_in_at=timezone.now() - dt.timedelta(hours=10))
        mine = self.get("dashboard/", user=self.ravi_user)["societies"][0]["myShift"]
        self.assertEqual(mine["shiftId"], shift["shiftId"])
        self.move(shift, ends_ago=5)
        self.post(f"shifts/{shift['shiftId']}/check-out/", user=self.ravi_user, expected=409)

    def test_a_time_without_a_zone_is_the_societys(self):
        zone = zone_of(self.green)
        at = (timezone.now() - dt.timedelta(hours=1)).astimezone(zone).replace(microsecond=0)
        data = self.report(occurred_at=at.replace(tzinfo=None).isoformat())
        self.assertEqual(dt.datetime.fromisoformat(data["occurredAt"]), at)

    def test_incident_time_limits(self):
        now = timezone.now()
        data = self.report(occurred_at=(now + dt.timedelta(minutes=2)).isoformat())
        self.assertLessEqual(dt.datetime.fromisoformat(data["occurredAt"]), timezone.now())
        self.report(occurred_at=(now + dt.timedelta(minutes=10)).isoformat(), expected=400)
        self.report(occurred_at=(now - dt.timedelta(days=31)).isoformat(), expected=400)

    def test_a_retry_is_one_report_and_reports_are_limited(self):
        first = self.report(key="a")
        self.assertEqual(self.report(key="a", expected=200)["incidentId"], first["incidentId"])
        self.report(key="a", title="Other", expected=409)
        for _ in range(19):
            self.report()
        self.report(expected=429)
        self.report(key="a", expected=200)
        self.report(user=self.admin)

    def test_an_admin_hides_a_photo(self):
        number = self.report()["incidentId"]
        photo = self.upload(f"incidents/{number}/photos/", "file", expected=201)["photoId"]
        link = self.get(f"incidents/{number}/photos/{photo}/")["url"]
        path = f"incidents/{number}/photos/{photo}/hide/"
        self.post(path, {"reason": "Private"}, user=self.ravi_user, expected=403)
        self.assertEqual(self.post(path, {"reason": "Private"}, expected=200)["photos"], [])
        self.post(path, {"reason": "Private"}, expected=409)
        self.get(f"incidents/{number}/photos/{photo}/", expected=404)
        self.assertEqual(APIClient().get(link).status_code, 404)

    def test_handover_is_written_in_time_and_the_newest_is_shown(self):
        old, new = self.running(), self.running(self.sam)
        for shift in (old, new):
            self.move(shift, checked_in_at=timezone.now())
        self.post("handover-reports/", {"shift_id": old["shiftId"], "notes": "Old"}, user=self.ravi_user)
        report = self.post("handover-reports/", {"shift_id": new["shiftId"], "notes": "New"}, user=self.sam_user)
        self.post(f"handover-reports/{report['handoverId']}/acknowledge/", user=self.ravi_user, expected=200)
        shown = self.get("dashboard/", user=self.ravi_user)["societies"][0]["latestHandover"]
        self.assertEqual(shown["notes"], "New")
        late = self.shift(days=9)
        self.move(late, ends_ago=13, checked_in_at=timezone.now() - dt.timedelta(hours=20))
        self.post("handover-reports/", {"shift_id": late["shiftId"], "notes": "x"}, user=self.ravi_user, expected=409)

    def test_gate_names_that_look_alike(self):
        for name in ("Ma\u200bin", "\uff2dain", " main "):
            self.post("gates/", {"society_id": self.green.pk, "name": name}, expected=409)

    def test_shifts_are_planned_at_most_a_year_ahead(self):
        self.shift(expected=400, date="9999-12-31", start_time="22:00", end_time="06:00")
        shift = self.shift()
        self.patch(f"shifts/{shift['shiftId']}/", {"date": "9999-12-31"}, expected=400)


class ShiftConcurrencyTests(TransactionTestCase):
    serialized_rollback = True

    def test_two_at_once_cannot_double_book(self):
        society = make_society("RWP", "GUARDRACE")
        rwp = make_user("9500000001")
        make_member(rwp, Roles.rwp_super_admin, organization=society.organization)
        staff = Staff.objects.create(
            society=society, name="G", phone="9600000009", staff_type="guard", joined_on=dt.date(2020, 1, 1)
        )
        gate = Gate.objects.create(society=society, name="M")
        body = {
            "guard_id": staff.pk, "gate_id": gate.pk, "date": str((timezone.now() + dt.timedelta(days=1)).date()),
            "start_time": "09:00", "end_time": "17:00",
        }
        client_token = access_token_for(rwp)
        results, barrier = [], threading.Barrier(2)

        def create():
            client = APIClient()
            client.credentials(HTTP_AUTHORIZATION=f"Bearer {client_token}")
            barrier.wait()
            try:
                results.append(client.post(BASE + "shifts/", body, format="json").status_code)
            finally:
                connection.close()

        threads = [threading.Thread(target=create) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(results), [201, 409])
