import datetime as dt

from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.security.dataclasses.request import CreateHandoverRequest
from smly_apps.security.models import HandoverReport, Incident
from smly_apps.security.views.common import audit, current_guard, own_shift
from smly_apps.visitors.expiry import waiting as waiting_visits
from smly_apps.visitors.models import Visit

WRITE_WITHIN = dt.timedelta(hours=12)
COLUMNS = {
    "id": "handoverId",
    "society_id": "societyId",
    "shift_id": "shiftId",
    "notes": "notes",
    "open_incidents": "openIncidents",
    "pending_visits": "pendingVisitors",
    "created_by__name": "createdBy",
    "created_at": "createdAt",
    "acknowledged_by__name": "acknowledgedBy",
    "acknowledged_at": "acknowledgedAt",
}


def handover_rows(queryset, values: str = "") -> list:
    return map_rows(list(queryset.values(*COLUMNS)), COLUMNS, values)


class HandoverView:
    data_get = "Data fetched successfully"
    data_create = "Handover recorded"
    data_acknowledge = "Handover acknowledged"

    def get_all_extract(self, params: GetAll, scope: TenantScope) -> Response:
        queryset = apply_list_params(HandoverReport.objects.for_scope(scope).order_by("-created_at", "-pk"), params)
        rows, meta = paginate(queryset.values(*COLUMNS), params)
        return success_response(self.data_get, {"data": map_rows(rows, COLUMNS, params.values), **meta})

    def create_extract(self, params: CreateHandoverRequest, scope: TenantScope, actor) -> Response:
        with transaction.atomic():
            shift = own_shift(scope, actor, params.shift_id, lock=True)
            if not shift.checked_in_at:
                raise Conflict(Constants.not_checked_in)
            if HandoverReport.objects.filter(shift=shift).exists():
                raise Conflict(Constants.handover_exists)
            if timezone.now() > shift.ends_at + WRITE_WITHIN:
                raise Conflict(Constants.handover_closed)
            waiting = Incident.objects.filter(society_id=shift.society_id, status=Incident.Status.OPEN)
            visits = Visit.objects.filter(waiting_visits(), society_id=shift.society_id)
            report = HandoverReport.objects.create(
                society=shift.society, shift=shift, notes=params.notes, created_by=actor,
                pending_visits=[
                    {"visitId": pk, "name": name, "flatNumber": flat}
                    for pk, name, flat in visits.order_by("pk").values_list("pk", "name", "flat__number")
                ],
                open_incidents=[
                    {"incidentId": pk, "number": number, "kind": kind, "title": title}
                    for pk, number, kind, title in waiting.order_by("number").values_list(
                        "pk", "number", "kind", "title"
                    )
                ],
            )
            audit("handover_created", report, actor, {"shift_id": shift.pk})
        return success_response(self.data_create, self._data(report), status.HTTP_201_CREATED)

    def acknowledge_extract(self, scope: TenantScope, actor, handover_id: int) -> Response:
        with transaction.atomic():
            report = (
                HandoverReport.objects.for_scope(scope)
                .select_for_update(of=("self",), no_key=True)
                .filter(pk=handover_id)
                .first()
            )
            if report is None or not current_guard(scope, report.society_id, actor):
                raise Http404
            if report.created_by_id == actor.pk:
                raise Conflict(Constants.handover_own)
            if report.acknowledged_at:
                raise Conflict(Constants.handover_done)
            report.acknowledged_by, report.acknowledged_at = actor, timezone.now()
            report.save(update_fields=["acknowledged_by", "acknowledged_at", "updated_at"])
            audit("handover_acknowledged", report, actor, {"shift_id": report.shift_id})
        return success_response(self.data_acknowledge, self._data(report))

    @staticmethod
    def _data(report: HandoverReport) -> dict:
        return handover_rows(HandoverReport.objects.filter(pk=report.pk))[0]
