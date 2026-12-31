import datetime as dt
import threading

from django.db import connection
from django.test import TransactionTestCase
from django.utils import timezone

from smly_apps.community.models import Poll, PollBallot, PollOption
from smly_apps.community.tests.test_posts import CommunityTestCase
from smly_apps.maintenance.tests.test_maintenance import make_flats
from smly_apps.payments.tests.test_payments import make_resident
from smly_apps.residents.models import Occupancy


class PollTests(CommunityTestCase):
    def setUp(self):
        super().setUp()
        # A poll needs three flats that may vote; these two are in the East wing.
        self.third, self.fourth = make_flats(self.green, ["103", "104"])
        for number, flat in enumerate((self.third, self.fourth)):
            flat.wing = self.wing
            flat.save()
            setattr(self, ["owner3", "owner4"][number], make_resident(self.green, flat, f"940000003{number}"))

    def poll(self, voters="residents", expected=201, user=None, **changes):
        closes = (timezone.now() + dt.timedelta(days=3)).replace(tzinfo=None, microsecond=0)
        body = {
            "society_id": self.green.pk, "question": "Paint the gate?", "options": ["Yes", "No"],
            "voters": voters, "closes_at": closes.isoformat(), **changes,
        }
        return self.com(user or self.admin, "post", "polls/", body, expected)

    def vote(self, user, poll, option=0, flat=None, expected=200):
        body = {"flat_id": (flat or self.flat).pk, "option_id": poll["options"][option]["optionId"]}
        return self.com(user, "post", f"polls/{poll['pollId']}/vote/", body, expected)

    def results(self, user, poll, expected=200):
        return self.com(user, "get", f"polls/{poll['pollId']}/results/", expected=expected)

    def test_one_vote_per_flat_and_live_secret_counts(self):
        poll = self.poll()
        self.assertEqual(self.told(self.tenant), ["poll_published"])
        voted = self.vote(self.tenant, poll)
        self.assertEqual(voted["myFlats"], [{"flatId": self.flat.pk, "canVote": False, "voted": True}])
        second = make_resident(self.green, self.flat, "9400000004", "tenant")
        self.vote(second, poll, 1, expected=409)
        # The landlord lives elsewhere: sees the poll and its counts, but has no say in this one.
        self.vote(self.resident, poll, expected=404)
        self.vote(self.neighbour, poll, 1, flat=self.second)
        found = self.results(self.resident, poll)
        self.assertEqual((found["totalVotes"], found["countsHidden"]), (2, True))
        self.assertEqual([row["votes"] for row in found["options"]], [None, None])
        self.vote(self.owner3, poll, flat=self.third)
        found = self.results(self.resident, poll)
        self.assertEqual((found["isOpen"], found["totalVotes"]), (True, 3))
        self.assertEqual([row["votes"] for row in found["options"]], [2, 1])
        self.assertNotIn("voted_by", str(found))

    def test_owner_only_voting_is_seen_by_the_tenant(self):
        poll = self.poll("owners")
        seen = self.com(self.tenant, "get", f"polls/{poll['pollId']}/")
        self.assertEqual(seen["myFlats"], [{"flatId": self.flat.pk, "canVote": False, "voted": False}])
        self.assertNotIn("publishedBy", seen)
        self.vote(self.tenant, poll, expected=404)
        self.vote(self.resident, poll)
        self.assertEqual(self.results(self.tenant, poll)["totalVotes"], 1)

    def test_closing(self):
        poll = self.poll()
        path = f"polls/{poll['pollId']}/close/"
        why = {"reason": "Decided at the meeting"}
        self.com(self.tenant, "post", path, why, 403)
        self.com(self.admin, "post", path, {}, 400)
        closed = self.com(self.admin, "post", path, why)
        self.assertEqual((closed["isOpen"], closed["closeReason"]), (False, why["reason"]))
        self.assertEqual(self.told(self.tenant)[-1], "poll_closed")
        self.com(self.admin, "post", path, why, 409)
        self.vote(self.tenant, poll, expected=409)
        late = self.poll()
        Poll.objects.filter(pk=late["pollId"]).update(closes_at=timezone.now() - dt.timedelta(minutes=1))
        self.vote(self.tenant, late, expected=409)
        self.assertFalse(self.results(self.tenant, late)["isOpen"])

    def test_who_and_what_is_refused(self):
        self.poll(expected=400, options=["Yes"])
        self.poll(expected=400, options=["Yes", "yes"])
        self.poll(expected=400, closes_at="2000-01-01T10:00")
        self.poll(user=self.tenant, expected=403)
        self.poll(society_id=self.blue.pk, expected=404)
        first, second = self.poll(), self.poll()
        self.vote(self.tenant, {**first, "options": second["options"]}, expected=404)
        self.vote(self.neighbour, first, flat=self.flat, expected=404)
        self.com(self.watch, "get", "polls/", expected=403)
        wing = self.poll(wing_ids=[self.wing.pk])
        self.results(self.neighbour, wing, expected=404)
        self.vote(self.neighbour, wing, flat=self.second, expected=404)
        Occupancy.objects.filter(resident__user=self.tenant).update(end_date=dt.date(2026, 1, 1))
        self.results(self.tenant, first, expected=403)


class TogetherTests(TransactionTestCase):
    """Two people of one flat voting at the same moment."""

    serialized_rollback = True

    def test_one_vote_counts(self):
        from smly_apps.common.tenancy import build_scope
        from smly_apps.community.dataclasses.request import VoteRequest
        from smly_apps.community.views.polls import PollView
        from smly_apps.testsupport.factories import make_society, make_user

        society = make_society("RWP", "VOTE")
        flat = make_flats(society, ["1"])[0]
        users = [make_resident(society, flat, f"940000001{n}", "tenant") for n in range(2)]
        poll = Poll.objects.create(
            society=society, question="?", voters="residents", published_by=make_user("9400000020"),
            closes_at=timezone.now() + dt.timedelta(days=1),
        )
        option = PollOption.objects.create(poll=poll, text="Yes", position=0)
        results = []

        def run(user):
            try:
                PollView().vote_extract(VoteRequest(flat.pk, option.pk), build_scope(user), user, poll.pk)
                results.append("voted")
            except Exception as error:
                results.append(type(error).__name__)
            finally:
                connection.close()

        threads = [threading.Thread(target=run, args=(user,)) for user in users]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        option.refresh_from_db()
        self.assertEqual(sorted(results), ["Conflict", "voted"])
        self.assertEqual((option.votes, PollBallot.objects.count()), (1, 1))
