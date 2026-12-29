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
from smly_apps.organizations.views.common import apply_changes
from smly_apps.security.dataclasses.request import CreateGateRequest
from smly_apps.security.models import Gate, GuardShift
from smly_apps.security.views.common import audit
from smly_apps.units.views.common import lock_society

COLUMNS = {
    "id": "gateId",
    "society_id": "societyId",
    "name": "name",
    "description": "description",
    "is_active": "isActive",
}


class GateView:
    data_get = "Data fetched successfully"
    data_create = "Gate created successfully"
    data_update = "Gate updated successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope) -> Response:
        queryset = apply_list_params(
            Gate.objects.for_scope(scope).order_by("name", "pk"), params, search_fields=("name",)
        )
        rows, meta = paginate(queryset.values(*COLUMNS), params)
        return success_response(self.data_get, {"data": map_rows(rows, COLUMNS, params.values), **meta})

    def create_extract(self, params: CreateGateRequest, scope: TenantScope, actor) -> Response:
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            gate = Gate.objects.create(society=society, name=params.name, description=params.description)
            audit("gate_created", gate, actor, {"name": gate.name})
        return success_response(self.data_create, self._data(gate), status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, gate_id: int) -> Response:
        with transaction.atomic():
            gate = Gate.objects.for_scope(scope).filter(pk=gate_id).first()
            if gate is None:
                raise Http404
            lock_society(scope, gate.society_id)
            gate.refresh_from_db()
            ahead = GuardShift.objects.filter(gate=gate, cancelled_at__isnull=True, ends_at__gt=timezone.now())
            if changes.get("is_active") is False and ahead.exists():
                raise Conflict(Constants.gate_in_use)
            apply_changes(
                gate, changes, actor, "gate_updated",
                organization_id=gate.organization_id, society_id=gate.society_id,
            )
        return success_response(self.data_update, self._data(gate))

    @staticmethod
    def _data(gate: Gate) -> dict:
        return map_rows(list(Gate.objects.filter(pk=gate.pk).values(*COLUMNS)), COLUMNS)[0]
