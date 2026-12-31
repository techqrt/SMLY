"""Goods and furniture going in or out. A resident of the flat answers, nobody else."""
from django.db import transaction
from django.utils import timezone
from rest_framework import status

from smly.constants import Constants
from smly_apps.common.exceptions import Conflict
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.gate_operations.dataclasses.request import CreateMovementRequest
from smly_apps.gate_operations.models import MaterialMovement
from smly_apps.gate_operations.views.common import COMMON, GateRecords, announce, find_flat, reachable
from smly_apps.units.views.common import lock_society
from smly_apps.visitors.expiry import require_current
from smly_apps.visitors.views.common import audit, earlier_entry, request_digest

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
        "moved_at": "movedAt",
    }
    staff_columns = {
        "registered_by__name": "registeredBy", "decided_by__name": "decidedBy", "moved_by__name": "movedBy",
    }
    entry_field = "moved_at"
    search_fields = ("items", "carrier", "plate", "flat__number")
    data_create = "Movement registered"
    data_approve = "Movement approved"
    data_reject = "Movement rejected"
    data_moved = "Recorded as moved"
    kind = "movement"
    already_decided = Constants.movement_decided

    def moved_extract(self, scope: TenantScope, actor, pk: int):
        """The gate records that the approved goods actually passed."""
        with transaction.atomic():
            row = self.locked(MaterialMovement.objects.for_scope(scope), pk)
            if row.status != Status.APPROVED:
                raise Conflict(Constants.movement_not_approved)
            if row.moved_at:
                raise Conflict(Constants.movement_done)
            require_current(row)
            row.moved_at, row.moved_by = timezone.now(), actor
            row.save()
            audit("movement_moved", row, actor, {"moved_at": row.moved_at})
            announce("movement_moved", row, "movementId")
        return success_response(self.data_moved, self.data(actor, pk))

    def create_extract(self, params: CreateMovementRequest, key: str, scope: TenantScope, actor):
        flat = find_flat(scope, params.flat_id)
        digest = request_digest(key, params)
        with transaction.atomic():
            lock_society(scope, flat.society_id)
            earlier = earlier_entry(MaterialMovement, flat.society, actor, key, digest)
            if earlier:
                return success_response(self.data_repeat, self.data(actor, earlier.pk))
            users = reachable(flat)
            values = vars(params).copy()
            del values["flat_id"]
            values.update(idempotency_key=key, request_hash=digest if key else "")
            row = MaterialMovement.objects.create(society=flat.society, flat=flat, registered_by=actor, **values)
            audit("movement_registered", row, actor, {"flat_id": flat.pk, "direction": row.direction})
            body = f"Goods going {row.direction} need your approval, flat {flat.number}"
            announce("movement_registered", row, "movementId", users, body, approval=True)
        return success_response(self.data_create, self.data(actor, row.pk), status.HTTP_201_CREATED)
