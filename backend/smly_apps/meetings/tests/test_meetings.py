import datetime as dt
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone

from smly.constants import Roles
from smly_apps.maintenance.tests.test_maintenance import make_flats
from smly_apps.meetings.models import Meeting
from smly_apps.meetings.tasks import remind_meetings
from smly_apps.notifications.models import Notification
from smly_apps.organizations.dates import zone_of
from smly_apps.organizations.tests.base import OrganizationTestCase
from smly_apps.payments.tests.test_payments import make_resident
from smly_apps.residents.models import Occupancy, Resident
from smly_apps.testsupport.factories import access_token_for, make_member, make_user

BASE = "/api/v1/meetings/"
PDF = b"%PDF-1.4 minutes"


class MeetingTestCase(OrganizationTestCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        override = override_settings(PRIVATE_MEDIA_ROOT=folder)
        override.enable()
        self.addCleanup(override.disable)
        flat, second = make_flats(self.green, ["101", "102"])
        self.resident = make_resident(self.green, flat, "9400000001")
        self.neighbour = make_resident(self.green, second, "9400000002", "tenant")
        self.first = Resident.objects.get(user=self.resident)
        self.other_one = Resident.objects.get(user=self.neighbour)

    def clock(self, **ahead) -> str:
        moment = timezone.now().astimezone(zone_of(self.green)) + dt.timedelta(**ahead)
        return moment.strftime("%Y-%m-%dT%H:%M:%S")

    def api(self, user, method, path="", body=None, expected=200):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.call(user, method, BASE + path, body)
        return self.data(response, expected)

    def meet(self, expected=201, user=None, **changes):
        body = {
            "society_id": self.green.pk, "title": "AGM", "agenda": "Budget", "place": "Club house",
            "starts_at": self.clock(days=7), "resident_ids": [self.first.pk], **changes,
        }
        return self.api(user or self.admin, "post", "", body, expected)

    def told(self, headline: str) -> set:
        found = Notification.objects.filter(title__startswith=f"{headline}:")
        return set(found.values_list("user_id", flat=True))

    def start(self, row: dict) -> str:
        Meeting.objects.filter(pk=row["meetingId"]).update(starts_at=timezone.now() - dt.timedelta(hours=1))
        return f"{row['meetingId']}/"


class InviteTests(MeetingTestCase):
    def test_only_the_invited_and_the_admin_read(self):
        row = self.meet()
        url = f"{row['meetingId']}/"
        self.assertEqual(self.api(self.resident, "get", url)["agenda"], "Budget")
        self.assertEqual(self.api(self.resident, "get", url)["invitees"], [])
        self.api(self.neighbour, "get", url, expected=404)
        self.api(self.guard, "get", url, expected=404)
        self.assertEqual(self.api(self.neighbour, "get")["data"], [])
        self.assertEqual(len(self.api(self.admin, "get", url)["invitees"]), 1)
        self.assertEqual(self.told("Meeting"), {self.resident.pk})

    def test_all_current_residents(self):
        self.meet(resident_ids=[], all_residents=True)
        self.assertEqual(self.told("Meeting"), {self.resident.pk, self.neighbour.pk})

    def test_naming_people_replaces_all_residents(self):
        row = self.meet(resident_ids=[], all_residents=True)
        url = f"{row['meetingId']}/"
        data = self.api(self.admin, "patch", url, {"resident_ids": [self.first.pk]})
        self.assertFalse(data["allResidents"])
        self.assertEqual([i["residentId"] for i in data["invitees"]], [self.first.pk])
        self.api(self.neighbour, "get", url, expected=404)

    def test_who_cannot_call_or_be_invited(self):
        self.meet(user=self.resident, expected=403)
        self.meet(resident_ids=[], expected=400)
        self.meet(resident_ids=[999999], expected=400)
        self.meet(starts_at=self.clock(days=-1), expected=400)
        outsider = make_user("9700000001")
        make_member(outsider, Roles.society_admin, self.blue)
        self.meet(user=outsider, expected=404)
        row = self.meet()
        self.api(outsider, "get", f"{row['meetingId']}/", expected=404)
        self.api(outsider, "delete", f"{row['meetingId']}/", expected=404)

    def test_moving_out_ends_the_invitation(self):
        row = self.meet()
        Occupancy.objects.filter(resident=self.first).update(end_date=timezone.localdate())
        self.api(self.resident, "get", f"{row['meetingId']}/", expected=404)

    def test_changes_tell_the_right_people(self):
        row = self.meet()
        url = f"{row['meetingId']}/"
        self.api(self.admin, "patch", url, {"place": "Terrace", "resident_ids": [self.other_one.pk]})
        self.assertEqual(self.told("Meeting changed"), set())
        self.assertIn(self.neighbour.pk, self.told("Meeting"))
        self.api(self.resident, "get", url, expected=404)
        self.api(self.admin, "patch", url, {"place": "Hall"})
        self.assertEqual(self.told("Meeting changed"), {self.neighbour.pk})

    def test_cancelling_tells_and_keeps_the_meeting(self):
        row = self.meet()
        url = f"{row['meetingId']}/"
        self.assertIsNotNone(self.api(self.admin, "delete", url)["cancelledAt"])
        self.assertEqual(self.told("Meeting cancelled"), {self.resident.pk})
        self.api(self.admin, "patch", url, {"place": "Hall"}, 409)


class ChangeTests(MeetingTestCase):
    def test_a_repeated_press_calls_one_meeting(self):
        when = self.clock(days=3)
        self.meet(starts_at=when)
        self.meet(starts_at=when, title="agm", expected=409)
        self.meet(starts_at=when, title="Other")

    def test_a_started_meeting_keeps_its_details(self):
        row = self.meet()
        url = self.start(row)
        for change in ({"title": "New"}, {"place": "Hall"}, {"starts_at": self.clock(days=2)}):
            self.api(self.admin, "patch", url, change, 409)
        self.api(self.admin, "patch", url, {"resident_ids": [self.other_one.pk]})
        self.assertEqual(self.told("Meeting"), {self.resident.pk})
        self.assertEqual(self.told("Meeting invitation withdrawn"), set())

    def test_a_removed_person_is_told(self):
        row = self.meet()
        self.api(self.admin, "patch", f"{row['meetingId']}/", {"resident_ids": [self.other_one.pk]})
        self.assertEqual(self.told("Meeting invitation withdrawn"), {self.resident.pk})

    def test_a_new_resident_is_asked_to_coming_meetings_for_all(self):
        row = self.meet(resident_ids=[], all_residents=True)
        named = self.meet(title="Committee")
        third = make_flats(self.green, ["103"])[0]
        body = {"flat_id": third.pk, "relation": "owner", "name": "New", "phone": "9400000009", "lives_here": True}
        with self.captureOnCommitCallbacks(execute=True):
            self.data(self.call(self.admin, "post", "/api/v1/users/residents/", body), 201)
        newcomer = Resident.objects.get(user__phone="+919400000009").user
        self.assertIn(newcomer.pk, self.told("Meeting"))
        self.api(newcomer, "get", f"{row['meetingId']}/")
        self.api(newcomer, "get", f"{named['meetingId']}/", expected=404)


class MinutesTests(MeetingTestCase):
    def test_a_file_added_after_publishing_is_announced_and_can_go(self):
        row = self.meet()
        url = f"{row['meetingId']}/"

        def upload():
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client_class().post(
                    f"{BASE}{url}files/", {"file": SimpleUploadedFile("a.pdf", PDF)},
                    HTTP_AUTHORIZATION=f"Bearer {access_token_for(self.admin)}",
                )
            return response.json()["data"]["fileId"]

        before = upload()
        self.start(row)
        self.api(self.admin, "put", f"{url}minutes/", {"minutes": "Done"})
        self.api(self.admin, "post", f"{url}minutes/publish/", {})
        late = upload()
        self.assertEqual(self.told("Meeting file added"), {self.resident.pk})
        self.api(self.admin, "delete", f"{url}files/{before}/", expected=409)
        self.api(self.admin, "delete", f"{url}files/{late}/")

    def test_draft_publish_then_only_amend(self):
        row = self.meet()
        url = f"{row['meetingId']}/"
        self.api(self.admin, "put", f"{url}minutes/", {"minutes": "Draft"})
        self.api(self.admin, "post", f"{url}minutes/publish/", {}, 409)
        self.assertEqual(self.api(self.resident, "get", url)["minutes"], "")
        self.start(row)
        self.api(self.admin, "post", f"{url}minutes/amend/", {"note": "Early"}, 409)
        self.api(self.admin, "post", f"{url}minutes/publish/", {})
        self.assertEqual(self.api(self.resident, "get", url)["minutes"], "Draft")
        self.assertEqual(self.told("Minutes published"), {self.resident.pk})
        self.api(self.admin, "put", f"{url}minutes/", {"minutes": "Changed"}, 409)
        self.api(self.admin, "patch", url, {"title": "Changed"}, 409)
        self.api(self.admin, "delete", url, expected=409)
        data = self.api(self.admin, "post", f"{url}minutes/amend/", {"note": "Fund was 500"})
        self.assertEqual([a["note"] for a in data["amendments"]], ["Fund was 500"])
        self.api(self.resident, "put", f"{url}minutes/", {"minutes": "x"}, 403)

    def test_files_open_only_for_the_invited(self):
        row = self.meet()
        url = f"{BASE}{row['meetingId']}/files/"

        def upload(user, expected):
            response = self.client_class().post(
                url, {"file": SimpleUploadedFile("budget.pdf", PDF)},
                HTTP_AUTHORIZATION=f"Bearer {access_token_for(user)}",
            )
            self.assertEqual(response.status_code, expected, response.content)
            return response

        upload(self.resident, 403)
        file_id = upload(self.admin, 201).json()["data"]["fileId"]
        path = f"{row['meetingId']}/files/{file_id}/"
        self.api(self.neighbour, "get", path, expected=404)
        link = self.api(self.resident, "get", path)["url"]
        self.assertEqual(b"".join(self.client.get(link).streaming_content), PDF)
        Occupancy.objects.filter(resident=self.first).update(end_date=timezone.localdate())
        self.assertEqual(self.client.get(link).status_code, 404)


class ReminderTests(MeetingTestCase):
    def remind(self) -> int:
        with self.captureOnCommitCallbacks(execute=True):
            return remind_meetings()

    def test_once_within_the_day_before(self):
        row = self.meet()
        self.assertEqual(self.remind(), 0)
        Meeting.objects.filter(pk=row["meetingId"]).update(starts_at=timezone.now() + dt.timedelta(hours=3))
        self.assertEqual((self.remind(), self.remind()), (1, 0))
        self.assertEqual(self.told("Reminder"), {self.resident.pk})

    def test_not_for_a_meeting_called_at_short_notice_or_cancelled(self):
        self.meet(starts_at=self.clock(hours=2))
        row = self.meet()
        self.api(self.admin, "delete", f"{row['meetingId']}/")
        Meeting.objects.filter(pk=row["meetingId"]).update(starts_at=timezone.now() + dt.timedelta(hours=3))
        self.assertEqual(self.remind(), 0)
