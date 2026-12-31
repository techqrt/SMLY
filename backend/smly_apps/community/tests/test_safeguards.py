"""The gaps of the M15 break tests."""
import datetime as dt

from django.utils import timezone

from smly.constants import Roles
from smly_apps.community.models import Post
from smly_apps.community.tests.test_posts import BASE, CommunityTestCase
from smly_apps.maintenance.tests.test_maintenance import make_flats
from smly_apps.notifications.models import Notification, NotificationDelivery
from smly_apps.payments.tests.test_payments import make_resident
from smly_apps.testsupport.factories import make_member


class SafeguardTests(CommunityTestCase):
    def patch(self, kind, row, expected=200, **changes):
        return self.com(self.admin, "patch", f"{kind}/{row['postId']}/", changes, expected)

    def inbox(self, user) -> list:
        rows = Notification.objects.filter(user=user, hidden_at__isnull=True).order_by("pk")
        return [(row.event, row.body) for row in rows]

    def statuses(self, event) -> set:
        found = NotificationDelivery.objects.filter(notification__event=event)
        return set(found.values_list("status", flat=True))

    def test_a_year_that_cannot_be_read_back_is_refused(self):
        event = self.event()
        for value in ("0001-01-01T00:00", "9999-12-31T23:59"):
            self.patch("events", event, 400, starts_at=value)
            self.event(expected=400, ends_at=value)
        self.assertEqual(len(self.ids(self.tenant, "events")), 1)

    def test_a_stated_timezone_is_kept(self):
        event = self.event(starts_at="2030-03-01T10:00:00Z", ends_at="2030-03-01T12:00:00Z")
        self.assertEqual(event["startsAt"], "2030-03-01T10:00:00Z")
        local = self.event(starts_at="2030-03-01T10:00:00", ends_at="2030-03-01T12:00:00")
        self.assertEqual(local["startsAt"], "2030-03-01T04:30:00Z")

    def test_names_are_the_ones_this_society_typed(self):
        make_member(self.admin, Roles.society_admin, self.blue)
        type(self.admin).objects.filter(pk=self.admin.pk).update(name="BlueSecretName")
        self.assertNotIn("BlueSecretName", str(self.post()))

    def test_what_was_removed_or_redirected_is_not_sent(self):
        self.device(self.tenant, "phone-t")
        notice = self.post("notices")
        self.com(self.admin, "delete", f"notices/{notice['postId']}/")
        self.assertEqual(self.statuses("notice_published"), {"skipped"})
        self.assertEqual(self.inbox(self.tenant), [])
        other = self.post(wing_ids=[self.wing.pk])
        self.patch("announcements", other, wing_ids=[], body="Corrected")
        self.assertEqual(self.inbox(self.tenant), [("announcement_published", "Corrected")])
        event = self.event()
        self.com(self.admin, "delete", f"events/{event['postId']}/")
        self.assertEqual(self.statuses("event_published"), {"skipped"})
        self.assertEqual([name for name, _ in self.inbox(self.tenant)][1:], ["event_published", "event_cancelled"])

    def test_a_wrong_wing_leaves_the_inbox(self):
        notice = self.post("notices", wing_ids=[self.wing.pk])
        empty = type(self.wing).objects.create(society=self.green, building=self.flat.building, name="West")
        self.patch("notices", notice, wing_ids=[empty.pk])
        self.assertEqual(self.inbox(self.tenant), [])

    def test_a_moved_event_is_announced_even_to_repliers_of_a_quiet_one(self):
        event = self.event(notify=False)
        self.com(self.tenant, "post", f"events/{event['postId']}/reply/", {"flat_id": self.flat.pk, "coming": True})
        self.patch("events", event, place="Hall")
        self.assertEqual(self.told(self.tenant), ["event_updated"])
        self.assertIn("at Hall", self.inbox(self.tenant)[0][1])
        self.assertEqual(self.told(self.neighbour), [])
        self.com(self.admin, "delete", f"events/{event['postId']}/")
        self.assertEqual(self.told(self.tenant), ["event_updated", "event_cancelled"])

    def test_the_past_stays_as_it_was(self):
        event = self.event()
        self.patch("events", event, 400, starts_at="2020-01-01T10:00", ends_at="2020-01-01T11:00")
        Post.objects.filter(pk=event["postId"]).update(
            starts_at=timezone.now() - dt.timedelta(days=2), ends_at=timezone.now() - dt.timedelta(days=1)
        )
        self.patch("events", event, 409, place="Elsewhere")
        self.com(self.admin, "delete", f"events/{event['postId']}/", expected=409)
        self.patch("events", event, title="Spelling fixed")

    def test_an_edit_shows_and_can_be_announced(self):
        notice = self.post("notices")
        self.assertIsNone(notice["editedAt"])
        self.assertTrue(self.patch("notices", notice, body="Pay 5000")["editedAt"])
        self.assertEqual(self.told(self.tenant), ["notice_published"])
        self.patch("notices", notice, body="Pay 6000", notify=True)
        self.assertEqual(self.told(self.tenant), ["notice_published", "notice_updated"])

    def test_a_double_press_publishes_once(self):
        body = {"society_id": self.green.pk, "title": "Once", "body": "Only"}

        def send(expected, **changes):
            with self.captureOnCommitCallbacks(execute=True):
                return self.data(self.call(
                    self.admin, "post", BASE + "announcements/", {**body, **changes}, HTTP_IDEMPOTENCY_KEY="k1"
                ), expected)

        first = send(201)
        self.assertEqual(send(200)["postId"], first["postId"])
        send(409, title="Another")
        self.assertEqual(self.told(self.tenant), ["announcement_published"])


class PollSafeguardTests(CommunityTestCase):
    def setUp(self):
        super().setUp()
        self.third = make_flats(self.green, ["103"])[0]
        self.owner3 = make_resident(self.green, self.third, "9400000030")

    def poll(self, expected=201, key="", **changes):
        closes = (timezone.now() + dt.timedelta(days=3)).replace(tzinfo=None, microsecond=0)
        body = {
            "society_id": self.green.pk, "question": "Paint?", "options": ["Yes", "No"],
            "voters": "residents", "closes_at": closes.isoformat(), **changes,
        }
        headers = {"HTTP_IDEMPOTENCY_KEY": key} if key else {}
        with self.captureOnCommitCallbacks(execute=True):
            return self.data(self.call(self.admin, "post", BASE + "polls/", body, **headers), expected)

    def test_a_small_audience_is_refused(self):
        self.poll(expected=400, wing_ids=[self.wing.pk])
        self.poll(expected=400, voters="owners")

    def test_a_double_press_publishes_one_poll(self):
        closes = "2030-01-01T10:00"
        first = self.poll(key="p1", closes_at=closes)
        self.assertEqual(self.poll(200, key="p1", closes_at=closes)["pollId"], first["pollId"])

    def test_a_withdrawn_poll_leaves_residents_and_they_hear_why(self):
        poll = self.poll()
        path = f"polls/{poll['pollId']}/"
        self.com(self.tenant, "post", path + "withdraw/", {"reason": "x"}, 403)
        self.com(self.admin, "post", path + "withdraw/", {}, 400)
        done = self.com(self.admin, "post", path + "withdraw/", {"reason": "Wrong question"})
        self.assertEqual((done["withdrawReason"], done["isOpen"]), ("Wrong question", False))
        self.com(self.tenant, "get", path, expected=404)
        self.com(self.tenant, "get", path + "results/", expected=404)
        vote = {"flat_id": self.flat.pk, "option_id": poll["options"][0]["optionId"]}
        self.com(self.tenant, "post", path + "vote/", vote, 404)
        self.com(self.admin, "post", path + "close/", {"reason": "x"}, 409)
        self.com(self.admin, "post", path + "withdraw/", {"reason": "x"}, 409)
        shown = Notification.objects.filter(user=self.tenant, hidden_at__isnull=True)
        self.assertEqual([row.event for row in shown], ["poll_withdrawn"])
