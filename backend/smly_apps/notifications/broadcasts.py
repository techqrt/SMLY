"""Messages to residents: an admin's broadcast, and an emergency alert."""
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Count
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import Throttled

from smly.constants import Constants

from smly_apps.access.holders import holders_of
from smly_apps.access.permission_registry import Perm
from smly_apps.accounts.models import User
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.names import known_as
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.notifications.events import GUARD, publish, society_group
from smly_apps.notifications.models import Broadcast, Notification, NotificationDelivery
from smly_apps.organizations.models import Society
from smly_apps.residents.models import Occupancy
from smly_apps.units.models import Flat, Wing
from smly_apps.units.views.common import lock_society

COLUMNS = {
    "id": "broadcastId",
    "society_id": "societyId",
    "title": "title",
    "body": "body",
    "audience": "audience",
    "urgent": "urgent",
    "sent_by_id": "sentBy",
    "withdrawn_at": "withdrawnAt",
    "created_at": "createdAt",
}
# A second emergency from the same person this soon needs their confirmation.
REPEAT = timedelta(minutes=2)


def _residents(row: Broadcast) -> list:
    current = Occupancy.objects.filter(
        society_id=row.society_id, end_date__isnull=True, resident__is_active=True
    )
    if row.audience == Broadcast.Audience.WING:
        current = current.filter(flat__wing_id=row.wing_id)
    elif row.audience == Broadcast.Audience.FLATS:
        current = current.filter(flat_id__in=row.flats)
    return list(set(current.values_list("resident__user_id", flat=True)))


def _with_counts(found: list, values: str = "") -> list:
    ids = [row["id"] for row in found]
    recipients = dict(
        Notification.objects.filter(broadcast_id__in=ids).values_list("broadcast_id").annotate(n=Count("pk"))
    )
    deliveries: dict = {}
    grouped = NotificationDelivery.objects.filter(notification__broadcast_id__in=ids).values_list(
        "notification__broadcast_id", "channel", "status"
    )
    for pk, channel, state, count in grouped.annotate(n=Count("pk")):
        deliveries.setdefault(pk, {}).setdefault(channel, {})[state] = count
    people: dict = {}
    for row in found:
        people.setdefault(row["society_id"], set()).add(row["sent_by_id"])
    people = {society: known_as(society, users) for society, users in people.items()}
    found = [{**row, "sent_by_id": people[row["society_id"]][row["sent_by_id"]][0]} for row in found]
    data = map_rows(found, COLUMNS, values)
    if not values:
        for pk, row in zip(ids, data):
            row["recipients"], row["deliveries"] = recipients.get(pk, 0), deliveries.get(pk, {})
    return data


class BroadcastView:
    data_get = "Data fetched successfully"
    data_sent = "Sent"
    data_repeat = "Already sent"
    data_withdrawn = "Withdrawn"

    def get_all_extract(self, params: GetAll, scope: TenantScope):
        queryset = apply_list_params(
            Broadcast.objects.filter(society_id__in=scope.society_ids).order_by("-created_at", "-pk"),
            params, search_fields=("title", "body"),
        )
        found, meta = paginate(queryset.values(*COLUMNS), params)
        return success_response(self.data_get, {"data": _with_counts(list(found), params.values), **meta})

    def send_extract(self, params: dict, scope: TenantScope, actor, urgent: bool = False):
        """`scope` is narrowed to who may send."""
        with transaction.atomic():
            society = self._hold(scope, params["society_id"], actor, urgent)
            audience = params.get("audience", Broadcast.Audience.SOCIETY)
            flats = sorted(set(params["flat_ids"])) if audience == Broadcast.Audience.FLATS else []
            wing_id = params["wing_id"] if audience == Broadcast.Audience.WING else None
            asked = (params["title"], params["body"], urgent, audience, wing_id, flats)
            earlier = Broadcast.objects.filter(society=society, request_id=params["request_id"]).first()
            if earlier:
                sent = (earlier.title, earlier.body, earlier.urgent, earlier.audience, earlier.wing_id, earlier.flats)
                if sent != asked:
                    raise Conflict(Constants.broadcast_id_reused)
                return self._answer(self.data_repeat, earlier.pk)
            self._limit(society, actor, urgent, params.get("confirm", False))
            if wing_id and not Wing.objects.filter(pk=wing_id, society=society).exists():
                raise Http404
            if flats and Flat.objects.filter(pk__in=flats, society=society).count() != len(flats):
                raise Http404
            try:
                row = Broadcast.objects.create(
                    society=society, title=params["title"], body=params["body"], audience=audience,
                    wing_id=wing_id, flats=flats, urgent=urgent, sent_by=actor, request_id=params["request_id"],
                )
            except IntegrityError:
                # Someone else used this request_id at the same moment.
                raise Conflict(Constants.broadcast_id_reused) from None
            self._publish(row, actor)
            record_audit(
                action="emergency_alert_sent" if urgent else "broadcast_sent", entity=row, actor=actor,
                new_values={"title": row.title, "audience": row.audience},
                organization_id=row.organization_id, society_id=row.society_id,
            )
        return self._answer(self.data_sent, row.pk, status.HTTP_201_CREATED)

    def withdraw_extract(self, params: dict, scope: TenantScope, actor, broadcast_id: int):
        """A false alarm or a wrong send: taken out of the inboxes, and the same people are told."""
        broadcasters = scope.restrict_to_permissions((Perm.notification_broadcast,)).society_ids
        with transaction.atomic():
            row = (
                Broadcast.objects.select_for_update(no_key=True)
                .filter(pk=broadcast_id, society_id__in=scope.society_ids).first()
            )
            # A guard may take back only their own alarm.
            if row is None or (row.society_id not in broadcasters and not (row.urgent and row.sent_by_id == actor.pk)):
                raise Http404
            if row.withdrawn_at:
                raise Conflict(Constants.broadcast_withdrawn)
            row.withdrawn_at, row.withdrawn_by, row.withdraw_reason = timezone.now(), actor, params["reason"]
            row.save()
            sent = Notification.objects.filter(broadcast=row)
            users = list(sent.values_list("user_id", flat=True))
            NotificationDelivery.objects.filter(
                notification__broadcast=row, status=NotificationDelivery.Status.QUEUED
            ).update(status=NotificationDelivery.Status.SKIPPED, reason="Withdrawn", updated_at=timezone.now())
            sent.update(hidden_at=timezone.now())
            kind = "emergency" if row.urgent else "broadcast"
            publish(
                f"{kind}_withdrawn", {"broadcastId": row.pk, "societyId": row.society_id},
                [society_group(row.society_id, GUARD)] if row.urgent else [], users=users,
                title=f"Withdrawn: {row.title}"[:150], body=row.withdraw_reason, strict=True,
            )
            record_audit(
                action="broadcast_withdrawn", entity=row, actor=actor, new_values={"reason": row.withdraw_reason},
                organization_id=row.organization_id, society_id=row.society_id,
            )
        return self._answer(self.data_withdrawn, row.pk)

    @staticmethod
    def _hold(scope: TenantScope, society_id: int, actor, urgent: bool):
        """A broadcast takes the society lock. An emergency must not wait behind one, so it
        takes only its sender's, which still makes a double press count once."""
        if not urgent:
            return lock_society(scope, society_id)
        if society_id not in scope.society_ids:
            raise Http404
        User.objects.select_for_update(no_key=True).get(pk=actor.pk)
        return Society.objects.get(pk=society_id)

    @staticmethod
    def _limit(society, actor, urgent: bool, confirmed: bool) -> None:
        recent = Broadcast.objects.filter(society=society, urgent=urgent)
        if urgent:
            if not confirmed and recent.filter(sent_by=actor, created_at__gt=timezone.now() - REPEAT).exists():
                raise Conflict(Constants.emergency_repeat)
            return
        day = recent.filter(created_at__gt=timezone.now() - timedelta(days=1))
        if day.count() >= settings.BROADCAST_MAX_PER_DAY:
            raise Throttled(detail=Constants.broadcast_too_many)

    @staticmethod
    def _publish(row: Broadcast, actor) -> None:
        event = "emergency_alert" if row.urgent else "broadcast_message"
        data = {"broadcastId": row.pk, "societyId": row.society_id}
        options = {"title": row.title, "broadcast": row, "strict": True}
        residents, groups = _residents(row), []
        if row.urgent:
            # Guards and admins are told too, and who raised it.
            staff = {
                *holders_of(row.society_id, Perm.notification_broadcast),
                *holders_of(row.society_id, Perm.notification_emergency),
            } - {actor.pk}
            residents = [u for u in residents if u not in staff]
            by = f" (sent by {known_as(row.society_id, [actor.pk])[actor.pk][0]})"
            groups = [society_group(row.society_id, GUARD)]
            publish(event, data, [], users=sorted(staff), body=row.body[: 300 - len(by)] + by, **options)
        publish(event, data, groups, users=residents, body=row.body, **options)

    @staticmethod
    def _answer(message: str, pk: int, code: int = status.HTTP_200_OK):
        found = list(Broadcast.objects.filter(pk=pk).values(*COLUMNS))
        return success_response(message, _with_counts(found)[0], code)
