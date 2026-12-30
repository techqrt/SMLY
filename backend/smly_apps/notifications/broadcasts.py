"""Messages to residents: an admin's broadcast, and an emergency alert."""
from django.db import transaction
from django.db.models import Count
from django.http import Http404
from rest_framework import status

from smly_apps.access.holders import holders_of
from smly_apps.access.permission_registry import Perm
from smly_apps.audit.writer import record_audit
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.notifications.events import publish
from smly_apps.notifications.models import Broadcast, Notification, NotificationDelivery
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
    "sent_by__name": "sentBy",
    "created_at": "createdAt",
}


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
    data = map_rows(found, COLUMNS, values)
    if not values:
        for pk, row in zip(ids, data):
            row["recipients"], row["deliveries"] = recipients.get(pk, 0), deliveries.get(pk, {})
    return data


class BroadcastView:
    data_get = "Data fetched successfully"
    data_sent = "Sent"
    data_repeat = "Already sent"

    def get_all_extract(self, params: GetAll, scope: TenantScope):
        queryset = apply_list_params(
            Broadcast.objects.filter(society_id__in=scope.society_ids).order_by("-created_at", "-pk"),
            params, search_fields=("title", "body"),
        )
        found, meta = paginate(queryset.values(*COLUMNS), params)
        return success_response(self.data_get, {"data": _with_counts(list(found), params.values), **meta})

    def send_extract(self, params: dict, scope: TenantScope, actor, urgent: bool = False):
        """`scope` is narrowed to who may send. The society lock makes a repeat wait and see the first."""
        with transaction.atomic():
            society = lock_society(scope, params["society_id"])
            earlier = Broadcast.objects.filter(society=society, request_id=params["request_id"]).first()
            if earlier:
                return self._answer(self.data_repeat, earlier.pk)
            audience = params.get("audience", Broadcast.Audience.SOCIETY)
            wing, flats = None, []
            if audience == Broadcast.Audience.WING:
                wing = Wing.objects.filter(pk=params["wing_id"], society=society).first()
                if wing is None:
                    raise Http404
            elif audience == Broadcast.Audience.FLATS:
                flats = sorted(set(params["flat_ids"]))
                if Flat.objects.filter(pk__in=flats, society=society).count() != len(flats):
                    raise Http404
            row = Broadcast.objects.create(
                society=society, title=params["title"], body=params["body"], audience=audience,
                wing=wing, flats=flats, urgent=urgent, sent_by=actor, request_id=params["request_id"],
            )
            self._publish(row, actor)
            record_audit(
                action="emergency_alert_sent" if urgent else "broadcast_sent", entity=row, actor=actor,
                new_values={"title": row.title, "audience": row.audience},
                organization_id=row.organization_id, society_id=row.society_id,
            )
        return self._answer(self.data_sent, row.pk, status.HTTP_201_CREATED)

    @staticmethod
    def _publish(row: Broadcast, actor) -> None:
        event = "emergency_alert" if row.urgent else "broadcast_message"
        data = {"broadcastId": row.pk, "societyId": row.society_id}
        options = {"title": row.title, "broadcast": row, "strict": True}
        residents = _residents(row)
        admins = []
        if row.urgent:
            # The admins are told who raised it.
            admins = [u for u in holders_of(row.society_id, Perm.notification_broadcast) if u != actor.pk]
            residents = [u for u in residents if u not in admins]
            by = f" (sent by {actor.name or 'a guard or admin'})"
            publish(event, data, [], users=admins, body=row.body[: 300 - len(by)] + by, **options)
        publish(event, data, [], users=residents, body=row.body, **options)

    @staticmethod
    def _answer(message: str, pk: int, code: int = status.HTTP_200_OK):
        found = list(Broadcast.objects.filter(pk=pk).values(*COLUMNS))
        return success_response(message, _with_counts(found)[0], code)
