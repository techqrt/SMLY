"""Polls: one vote per flat, secret, with counts that show while voting is open."""
from django.db import transaction
from django.db.models import F
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError

from smly.constants import Constants
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.community.access import audience_of, full_societies, visible_polls
from smly_apps.community.models import Poll, PollBallot, PollOption
from smly_apps.community.views.common import messages, publisher_names, retract
from smly_apps.community.views.posts import checked_wings
from smly_apps.notifications.events import publish
from smly_apps.organizations.dates import local_time
from smly_apps.residents.access import current_occupancies
from smly_apps.residents.models import Occupancy
from smly_apps.units.views.common import lock_society
from smly_apps.visitors.views.common import request_digest

COLUMNS = {
    "id": "pollId",
    "society_id": "societyId",
    "question": "question",
    "details": "details",
    "wing_ids": "wingIds",
    "voters": "voters",
    "closes_at": "closesAt",
    "closed_at": "closedAt",
    "close_reason": "closeReason",
    "created_at": "createdAt",
}
# Residents never see account names (ADR 035).
STAFF_COLUMNS = {
    **COLUMNS, "published_by_id": "publishedBy",
    "withdrawn_at": "withdrawnAt", "withdraw_reason": "withdrawReason",
}
# Fewer eligible flats, or fewer votes counted, would show who chose what.
SECRET_FLOOR = 3


def _is_open(closes_at, closed_at, withdrawn_at=None) -> bool:
    return closed_at is None and withdrawn_at is None and closes_at > timezone.now()


def _may_vote(poll_voters: str, occupancy) -> bool:
    """Owners, wherever they live; or whoever lives in the flat."""
    if poll_voters == Poll.Voters.OWNERS:
        return occupancy.relation == occupancy.Relation.OWNER
    return occupancy.lives_here


def _eligible_flats(society_id: int, wing_ids: list, voters: str) -> int:
    current = Occupancy.objects.filter(society_id=society_id, end_date__isnull=True, resident__is_active=True)
    if wing_ids:
        current = current.filter(flat__wing_id__in=wing_ids)
    if voters == Poll.Voters.OWNERS:
        current = current.filter(relation=Occupancy.Relation.OWNER)
    else:
        current = current.filter(lives_here=True)
    return current.values("flat_id").distinct().count()


def _rows(ids: list, scope: TenantScope, user, values: str = "") -> list:
    full = full_societies(scope)
    found = {r["id"]: r for r in Poll.objects.filter(pk__in=ids).values(*STAFF_COLUMNS)}
    options: dict = {}
    voted: set = set()
    homes: list = []
    if not values:
        for row in PollOption.objects.filter(poll_id__in=ids).order_by("position"):
            options.setdefault(row.poll_id, []).append({"optionId": row.pk, "text": row.text})
        homes = list(current_occupancies(user, scope.society_ids).select_related("flat").order_by("flat_id"))
        voted = set(
            PollBallot.objects.filter(poll_id__in=ids, flat_id__in=[row.flat_id for row in homes])
            .values_list("poll_id", "flat_id")
        )
    names = publisher_names(found.values())
    result = []
    for pk in ids:
        row = found[pk]
        row["published_by_id"] = names[row["society_id"], row["published_by_id"]]
        columns = STAFF_COLUMNS if row["society_id"] in full else COLUMNS
        data = map_rows([{name: row[name] for name in columns}], columns, values)[0]
        if not values:
            is_open = _is_open(row["closes_at"], row["closed_at"], row["withdrawn_at"])
            data["isOpen"] = is_open
            data["options"] = options.get(pk, [])
            data["myFlats"] = [
                {
                    "flatId": home.flat_id,
                    "canVote": is_open and _may_vote(row["voters"], home) and (pk, home.flat_id) not in voted,
                    "voted": (pk, home.flat_id) in voted,
                }
                for home in homes
                if home.society_id == row["society_id"]
                and (not row["wing_ids"] or home.flat.wing_id in row["wing_ids"])
            ]
        result.append(data)
    return result


def _record(poll: Poll, action: str, actor, reason: str = "") -> None:
    values = {"question": poll.question, **({"reason": reason} if reason else {})}
    record_audit(
        action=f"community_{action}", entity=poll, actor=actor, new_values=values,
        organization_id=poll.organization_id, society_id=poll.society_id,
    )


def _tell(poll: Poll, what: str, title: str, body: str, users: list) -> None:
    publish(
        f"poll_{what}", {"pollId": poll.pk, "societyId": poll.society_id}, [],
        users=users, title=title[:150], body=body, queue=False,
    )


class PollView:
    data_get = "Data fetched successfully"
    data_create = "Poll published"
    data_repeat = "Already published"
    data_withdraw = "Poll withdrawn"
    data_vote = "Vote recorded"
    data_close = "Poll closed"

    def get_all_extract(self, params: GetAll, scope: TenantScope, user):
        queryset = apply_list_params(
            visible_polls(scope, user).order_by("-created_at", "-pk"),
            params, search_fields=("question", "details"),
        )
        found, meta = paginate(queryset.values_list("pk", flat=True), params)
        return success_response(self.data_get, {"data": _rows(found, scope, user, params.values), **meta})

    def get_extract(self, scope: TenantScope, user, poll_id: int):
        self._visible(scope, user, poll_id)
        return success_response(self.data_get, _rows([poll_id], scope, user)[0])

    def results_extract(self, scope: TenantScope, user, poll_id: int):
        poll = self._visible(scope, user, poll_id)
        options = list(poll.options.order_by("position"))
        total = sum(row.votes for row in options)
        hidden = total < SECRET_FLOOR
        data = {
            "pollId": poll.pk,
            "isOpen": _is_open(poll.closes_at, poll.closed_at, poll.withdrawn_at),
            "totalVotes": total,
            "countsHidden": hidden,
            "options": [
                {"optionId": row.pk, "text": row.text, "votes": None if hidden else row.votes}
                for row in options
            ],
        }
        return success_response(self.data_get, data)

    def create_extract(self, params, key: str, scope: TenantScope, actor):
        """`scope` is narrowed to who may publish. A repeated `Idempotency-Key` publishes once."""
        digest = request_digest(key, params) if key else ""
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            if key:
                earlier = Poll.objects.filter(society=society, published_by=actor, idempotency_key=key).first()
                if earlier:
                    if earlier.request_hash != digest:
                        raise Conflict(Constants.request_key_reused)
                    return success_response(self.data_repeat, _rows([earlier.pk], scope, actor)[0])
            closes_at = local_time(params.closes_at, society)
            if closes_at <= timezone.now():
                raise ValidationError({"closes_at": "Give a time in the future"})
            wing_ids = checked_wings(society.pk, params.wing_ids)
            if _eligible_flats(society.pk, wing_ids, params.voters) < SECRET_FLOOR:
                raise ValidationError({"wing_ids": f"At least {SECRET_FLOOR} flats must be able to vote"})
            poll = Poll.objects.create(
                society=society, question=params.question, details=params.details,
                wing_ids=wing_ids, voters=params.voters, closes_at=closes_at, published_by=actor,
                idempotency_key=key, request_hash=digest,
            )
            PollOption.objects.bulk_create(
                PollOption(poll=poll, text=text, position=position)
                for position, text in enumerate(params.options)
            )
            _record(poll, "poll_published", actor)
            if params.notify:
                publish(
                    "poll_published", {"pollId": poll.pk, "societyId": society.pk}, [],
                    users=audience_of(poll), title=poll.question[:150], body=poll.details, queue=False,
                )
        return success_response(self.data_create, _rows([poll.pk], scope, actor)[0], status.HTTP_201_CREATED)

    def vote_extract(self, params, scope: TenantScope, user, poll_id: int):
        """The ballot says the flat voted; the choice is only added to the option's count."""
        with transaction.atomic():
            seen = visible_polls(scope, user).filter(pk=poll_id)
            # Locked: two voters of one flat take turns, and closing cannot slip past the check.
            poll = Poll.objects.select_for_update(no_key=True).filter(pk__in=seen.values("pk")).first()
            if poll is None:
                raise Http404
            homes = current_occupancies(user, scope.society_ids).filter(
                flat_id=params.flat_id, society_id=poll.society_id
            )
            home = homes.select_related("flat").first()
            if home is None or not _may_vote(poll.voters, home):
                raise Http404
            if poll.wing_ids and home.flat.wing_id not in poll.wing_ids:
                raise Http404
            if not _is_open(poll.closes_at, poll.closed_at, poll.withdrawn_at):
                raise Conflict(Constants.poll_closed)
            if not poll.options.filter(pk=params.option_id).exists():
                raise Http404
            if PollBallot.objects.filter(poll=poll, flat_id=params.flat_id).exists():
                raise Conflict(Constants.poll_voted)
            PollBallot.objects.create(poll=poll, flat_id=params.flat_id, voted_by=user)
            PollOption.objects.filter(pk=params.option_id).update(votes=F("votes") + 1)
        return success_response(self.data_vote, _rows([poll.pk], scope, user)[0])

    def close_extract(self, params, scope: TenantScope, actor, poll_id: int):
        """Closing before time takes a reason, and the audience is told."""
        with transaction.atomic():
            poll = self._locked(scope, poll_id)
            if not _is_open(poll.closes_at, poll.closed_at, poll.withdrawn_at):
                raise Conflict(Constants.poll_closed)
            poll.closed_at, poll.closed_by, poll.close_reason = timezone.now(), actor, params.reason
            poll.save(update_fields=["closed_at", "closed_by", "close_reason", "updated_at"])
            _record(poll, "poll_closed", actor, params.reason)
            _tell(poll, "closed", f"Poll closed early: {poll.question}", params.reason, audience_of(poll))
        return success_response(self.data_close, _rows([poll.pk], scope, actor)[0])

    def withdraw_extract(self, params, scope: TenantScope, actor, poll_id: int):
        """A mistaken poll leaves residents' view; those told of it or voting in it hear why."""
        with transaction.atomic():
            poll = self._locked(scope, poll_id)
            if poll.withdrawn_at:
                raise Conflict(Constants.poll_withdrawn)
            poll.withdrawn_at, poll.withdrawn_by, poll.withdraw_reason = timezone.now(), actor, params.reason
            poll.save(update_fields=["withdrawn_at", "withdrawn_by", "withdraw_reason", "updated_at"])
            _record(poll, "poll_withdrawn", actor, params.reason)
            sent = messages(poll.society_id, pollId=poll.pk)
            users = {*sent.values_list("user_id", flat=True),
                     *poll.ballots.values_list("voted_by_id", flat=True)}
            retract(sent)
            _tell(poll, "withdrawn", f"Withdrawn: {poll.question}", params.reason, list(users))
        return success_response(self.data_withdraw, _rows([poll.pk], scope, actor)[0])

    @staticmethod
    def _locked(scope: TenantScope, poll_id: int) -> Poll:
        poll = (
            Poll.objects.select_for_update(no_key=True)
            .filter(pk=poll_id, society_id__in=scope.society_ids)
            .first()
        )
        if poll is None:
            raise Http404
        return poll

    @staticmethod
    def _visible(scope: TenantScope, user, poll_id: int) -> Poll:
        poll = visible_polls(scope, user).filter(pk=poll_id).first()
        if poll is None:
            raise Http404
        return poll
