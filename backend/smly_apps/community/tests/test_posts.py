import datetime as dt
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

from smly_apps.community.models import Post
from smly_apps.notifications.models import Notification
from smly_apps.payments.tests.test_payments import make_resident
from smly_apps.residents.models import Occupancy
from smly_apps.units.models import Wing
from smly_apps.visitors.tests.test_visitors import PNG, VisitorTestCase, client_for
from smly_apps.testsupport.factories import access_token_for

BASE = "/api/v1/community/"


class CommunityTestCase(VisitorTestCase):
    def setUp(self):
        super().setUp()
        self.wing = Wing.objects.create(society=self.green, building=self.flat.building, name="East")
        self.flat.wing = self.wing
        self.flat.save()
        self.tenant = make_resident(self.green, self.flat, "9400000003", "tenant")
        # The owner of the rented flat lives elsewhere.
        Occupancy.objects.filter(resident__user=self.resident).update(lives_here=False)

    def com(self, user, method, path, body=None, expected=200):
        with self.captureOnCommitCallbacks(execute=True):
            return self.data(self.call(user, method, BASE + path, body), expected)

    def post(self, kind="announcements", user=None, expected=201, **changes):
        body = {"society_id": self.green.pk, "title": "Water cut", "body": "Tomorrow 10 to 12", **changes}
        return self.com(user or self.admin, "post", f"{kind}/", body, expected)

    def event(self, days=2, expected=201, **changes):
        start = (timezone.now() + dt.timedelta(days=days)).replace(tzinfo=None, microsecond=0)
        changes = {
            "starts_at": start.isoformat(), "ends_at": (start + dt.timedelta(hours=2)).isoformat(),
            "place": "Clubhouse", **changes,
        }
        return self.post("events", expected=expected, **changes)

    def ids(self, user, kind="announcements") -> list:
        return [row["postId"] for row in self.com(user, "get", f"{kind}/")["data"]]

    def told(self, user) -> list:
        return list(Notification.objects.filter(user=user).order_by("pk").values_list("event", flat=True))


class AudienceTests(CommunityTestCase):
    def test_owner_and_tenant_see_the_same(self):
        post = self.post()
        for user in (self.resident, self.tenant, self.neighbour):
            self.assertEqual(self.ids(user), [post["postId"]])
            self.assertEqual(self.told(user), ["announcement_published"])
        self.assertNotIn("publishedBy", self.com(self.tenant, "get", f"announcements/{post['postId']}/"))
        self.assertEqual(post["publishedBy"], "Green Admin")

    def test_wing_posts_reach_that_wing_only(self):
        post = self.post(wing_ids=[self.wing.pk])["postId"]
        self.assertEqual(self.ids(self.resident), [post])
        self.assertEqual(self.ids(self.neighbour), [])
        self.assertEqual(self.told(self.neighbour), [])
        self.com(self.neighbour, "get", f"announcements/{post}/", expected=404)

    def test_who_is_refused(self):
        post = self.post()["postId"]
        self.com(self.watch, "get", "announcements/", expected=403)
        self.post(user=self.resident, expected=403)
        self.post(society_id=self.blue.pk, expected=404)
        self.post(wing_ids=[999999], expected=404)
        outsider = make_resident(self.blue, self.make_blue_flat(), "9400000009")
        self.com(outsider, "get", f"announcements/{post}/", expected=404)
        Occupancy.objects.filter(resident__user=self.tenant).update(end_date=dt.date(2026, 1, 1))
        self.com(self.tenant, "get", f"announcements/{post}/", expected=403)

    def make_blue_flat(self):
        from smly_apps.maintenance.tests.test_maintenance import make_flats

        return make_flats(self.blue, ["1"])[0]


class PostTests(CommunityTestCase):
    def test_announcement_expires_and_is_pinned_first(self):
        first = self.post(pinned=True)["postId"]
        second = self.post(title="Lift")["postId"]
        self.assertEqual(self.ids(self.tenant), [first, second])
        yesterday = (timezone.now() - dt.timedelta(days=2)).date().isoformat()
        self.com(self.admin, "patch", f"announcements/{first}/", {"shows_until": yesterday}, 400)
        Post.objects.filter(pk=first).update(shows_until=yesterday)
        self.assertEqual(self.ids(self.tenant), [second])
        self.assertEqual(len(self.ids(self.admin)), 2)
        self.assertEqual(self.told(self.tenant), ["announcement_published"] * 2)

    def test_notices_are_numbered_and_removal_hides(self):
        self.assertEqual(self.post("notices", notify=False)["number"], 1)
        second = self.post("notices", notify=False)
        self.assertEqual(second["number"], 2)
        self.assertEqual(self.told(self.tenant), [])
        pk = second["postId"]
        self.com(self.admin, "delete", f"notices/{pk}/")
        self.com(self.tenant, "get", f"notices/{pk}/", expected=404)
        self.assertIsNotNone(self.com(self.admin, "get", f"notices/{pk}/")["removedAt"])
        self.com(self.admin, "patch", f"notices/{pk}/", {"title": "x"}, 409)
        # A kind is its own list.
        self.com(self.admin, "get", f"announcements/{pk}/", expected=404)

    def test_a_notification_fault_does_not_fail_the_post(self):
        with mock.patch("smly_apps.notifications.events.store", side_effect=RuntimeError):
            with self.assertLogs("smly_apps.notifications.events", "ERROR"):
                self.post()
        self.assertEqual(Post.objects.count(), 1)


class EventTests(CommunityTestCase):
    def test_one_reply_per_flat(self):
        pk = self.event()["postId"]
        path = f"events/{pk}/reply/"
        body = {"flat_id": self.flat.pk, "coming": True, "people": 3}
        self.assertEqual(
            self.com(self.tenant, "post", path, body)["myReplies"],
            [{"flatId": self.flat.pk, "coming": True, "people": 3}],
        )
        second = make_resident(self.green, self.flat, "9400000004", "tenant")
        self.com(second, "post", path, {**body, "people": 2})
        self.com(self.neighbour, "post", path, {"flat_id": self.second.pk, "coming": False, "people": 4})
        found = self.com(self.admin, "get", f"events/{pk}/replies/")
        self.assertEqual((found["totalCount"], found["comingFlats"], found["people"]), (2, 1, 2))
        # The owner sees the flat's answer, but whoever lives there gives it.
        self.assertEqual(self.com(self.resident, "get", f"events/{pk}/")["myReplies"][0]["people"], 2)
        self.com(self.resident, "post", path, body, 404)
        self.com(self.neighbour, "post", path, body, 404)
        self.com(self.tenant, "get", f"events/{pk}/replies/", expected=403)

    def test_cancelled_or_started_events_take_no_reply(self):
        pk = self.event()["postId"]
        body = {"flat_id": self.flat.pk, "coming": True}
        self.com(self.admin, "delete", f"events/{pk}/")
        self.assertEqual(self.told(self.tenant), ["event_published", "event_cancelled"])
        self.assertIsNotNone(self.com(self.tenant, "get", f"events/{pk}/")["removedAt"])
        self.com(self.tenant, "post", f"events/{pk}/reply/", body, 409)
        later = self.event()["postId"]
        Post.objects.filter(pk=later).update(starts_at=timezone.now() - dt.timedelta(minutes=1))
        self.com(self.tenant, "post", f"events/{later}/reply/", body, 409)

    def test_times_are_the_societys_and_checked(self):
        made = self.event(starts_at="2030-01-05T18:00", ends_at="2030-01-05T20:00")
        self.assertEqual(made["startsAt"], "2030-01-05T12:30:00Z")
        self.event(days=-1, expected=400)
        self.event(expected=400, ends_at="2000-01-01T10:00")
        self.com(self.admin, "patch", f"events/{made['postId']}/", {"ends_at": "2030-01-05T17:00"}, 400)


class FileTests(CommunityTestCase):
    def attach(self, pk, user=None, content=PNG, expected=201):
        response = client_for(access_token_for(user or self.admin)).post(
            f"{BASE}notices/{pk}/files/", {"file": SimpleUploadedFile("agenda.png", content)}, format="multipart"
        )
        return self.data(response, expected)

    def test_files_open_only_for_the_audience(self):
        pk = self.post("notices", wing_ids=[self.wing.pk])["postId"]
        self.attach(pk, self.tenant, expected=403)
        self.attach(pk, content=b"MZ not an image", expected=400)
        file_id = self.attach(pk)["fileId"]
        path = f"notices/{pk}/files/{file_id}/"
        url = self.com(self.tenant, "get", path)["url"]
        self.assertEqual(client_for(access_token_for(self.tenant)).get(url).status_code, 200)
        self.com(self.neighbour, "get", path, expected=404)
        self.com(self.tenant, "delete", path, expected=403)
        Occupancy.objects.filter(resident__user=self.tenant).update(end_date=dt.date(2026, 1, 1))
        self.assertEqual(self.client.get(url).status_code, 404)
        self.com(self.admin, "delete", path)
        self.com(self.resident, "get", path, expected=404)
        self.assertEqual(self.com(self.admin, "get", f"notices/{pk}/")["files"], [])
