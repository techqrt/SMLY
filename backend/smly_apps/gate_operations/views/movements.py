"""Goods and furniture going in or out. A resident of the flat answers, nobody else."""
from django.db import transaction
from rest_framework import status

from smly.constants import Constants
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.gate_operations.dataclasses.request import CreateMovementRequest
from smly_apps.gate_operations.models import MaterialMovement
from smly_apps.gate_operations.views.common import COMMON, GateRecords, announce, find_flat, reachable
from smly_apps.visitors.views.common import audit

Status = MaterialMovement.Status


class MovementView(GateRecords):
    model = MaterialMovement
    columns = {
        "id": "movementId",
        **COMMON,
        "direction": "direction",
        "items": "items",
        "carrier": "carrier",
        "plate": "plate",
        "status": "status",
        "decided_at": "decidedAt",
    }
    staff_columns = {"registered_by__name": "registeredBy", "decided_by__name": "decidedBy"}
    search_fields = ("items", "carrier", "plate", "flat__number")
    data_create = "Movement registered"
    data_approve = "Movement approved"
    data_reject = "Movement rejected"
    kind = "movement"
    already_decided = Constants.movement_decided

    def create_extract(self, params: CreateMovementRequest, scope: TenantScope, actor):
        flat = find_flat(scope, params.flat_id)
        with transaction.atomic():
            users = reachable(flat)
            values = vars(params).copy()
            del values["flat_id"]
            row = MaterialMovement.objects.create(society=flat.society, flat=flat, registered_by=actor, **values)
            audit("movement_registered", row, actor, {"flat_id": flat.pk, "direction": row.direction})
            body = f"Goods going {row.direction} need your approval, flat {flat.number}"
            announce("movement_registered", row, "movementId", users, body, approval=True)
        return success_response(self.data_create, self.data(actor, row.pk), status.HTTP_201_CREATED)
