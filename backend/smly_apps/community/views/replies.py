"""Whether a flat is coming to an event."""
from django.db import transaction
from django.db.models import Count, Q, Sum
from django.http import Http404

from smly.constants import Constants
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.names import known_as
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.community.access import visible_posts
from smly_apps.community.models import EventReply, Post
from smly_apps.community.views.common import rows, started
from smly_apps.residents.access import current_occupancies

COLUMNS = {
    "flat_id": "flatId",
    "flat__number": "flatNumber",
    "flat__building__name": "buildingName",
    "coming": "coming",
    "people": "people",
    "replied_by_id": "repliedBy",
    "updated_at": "repliedAt",
}


class ReplyView:
    data_get = "Data fetched successfully"
    data_reply = "Reply recorded"

    def reply_extract(self, params, scope: TenantScope, user, post_id: int):
        with transaction.atomic():
            seen = visible_posts(scope, user, Post.Kind.EVENT).filter(pk=post_id)
            # Locked, so a cancellation cannot slip past the check.
            event = Post.objects.select_for_update().filter(pk__in=seen.values("pk")).first()
            if event is None:
                raise Http404
            # Whoever lives in the flat answers for it.
            home = (
                current_occupancies(user, scope.society_ids)
                .filter(flat_id=params.flat_id, society_id=event.society_id, lives_here=True)
                .select_related("flat")
                .first()
            )
            if home is None or (event.wing_ids and home.flat.wing_id not in event.wing_ids):
                raise Http404
            if event.removed_at or started(event):
                raise Conflict(Constants.community_event_closed)
            EventReply.objects.update_or_create(
                event=event, flat_id=params.flat_id,
                defaults={
                    "coming": params.coming,
                    "people": params.people if params.coming else 0,
                    "replied_by": user,
                },
            )
        return success_response(self.data_reply, rows([event.pk], scope, user)[0])

    def get_all_extract(self, params: GetAll, scope: TenantScope, post_id: int):
        """`scope` is narrowed to who may publish."""
        event = Post.objects.filter(pk=post_id, kind=Post.Kind.EVENT, society_id__in=scope.society_ids).first()
        if event is None:
            raise Http404
        replies = EventReply.objects.filter(event=event)
        totals = replies.aggregate(comingFlats=Count("pk", filter=Q(coming=True)), people=Sum("people"))
        queryset = apply_list_params(replies.order_by("flat__number", "pk"), params)
        found, meta = paginate(queryset.values(*COLUMNS), params)
        found = list(found)
        names = known_as(event.society_id, [row["replied_by_id"] for row in found])
        for row in found:
            row["replied_by_id"] = names[row["replied_by_id"]][0]
        data = map_rows(found, COLUMNS, params.values)
        return success_response(
            self.data_get,
            {"data": data, "comingFlats": totals["comingFlats"], "people": totals["people"] or 0, **meta},
        )
