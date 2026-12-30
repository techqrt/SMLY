from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError

from smly.constants import Constants
from smly_apps.access.permission_registry import Perm
from smly_apps.common.exceptions import Conflict
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.gate_operations.dataclasses.request import CreateDeliveryRequest, ReceiveRequest
from smly_apps.gate_operations.models import Delivery
from smly_apps.gate_operations.views.common import (
    COMMON,
    GateRecords,
    announce,
    find_flat,
    find_gate,
    reachable,
)
from smly_apps.visitors.access import resident_visits, viewer_occupancies, viewers_of
from smly_apps.units.views.common import lock_society
from smly_apps.visitors.expiry import require_current
from smly_apps.visitors.views.common import audit, earlier_entry, request_digest

Status = Delivery.Status


class DeliveryView(GateRecords):
    model = Delivery
    columns = {
        "id": "deliveryId",
        **COMMON,
        "gate_id": "gateId",
        "kind": "kind",
        "company": "company",
        "person": "person",
        "phone": "phone",
        "status": "status",
        "decided_at": "decidedAt",
        "checked_in_at": "checkedInAt",
        "checked_out_at": "checkedOutAt",
        "left_at_gate_at": "leftAtGateAt",
        "received_at": "receivedAt",
        "collected_by": "collectedBy",
        "closed_automatically": "closedAutomatically",
    }
    staff_columns = {
        "registered_by__name": "registeredBy", "decided_by__name": "decidedBy",
        "received_by__name": "confirmedBy",
    }
    entry_field = "checked_in_at"
    search_fields = ("person", "company", "phone", "flat__number")
    data_create = "Delivery registered"
    data_in = "Entry recorded"
    data_out = "Exit recorded"
    data_received = "Receipt confirmed"
    data_left = "Recorded as left at the gate"
    data_approve = "Delivery approved"
    data_reject = "Delivery rejected"
    kind = "delivery"
    already_decided = Constants.delivery_decided

    def create_extract(self, params: CreateDeliveryRequest, key: str, scope: TenantScope, actor):
        flat = find_flat(scope, params.flat_id)
        digest = request_digest(key, params)
        with transaction.atomic():
            lock_society(scope, flat.society_id)
            earlier = earlier_entry(Delivery, flat.society, actor, key, digest)
            if earlier:
                return success_response(self.data_repeat, self.data(actor, earlier.pk))
            users = reachable(flat)
            values = vars(params).copy()
            values["gate"] = find_gate(flat.society_id, values.pop("gate_id"))
            del values["flat_id"]
            values.update(idempotency_key=key, request_hash=digest if key else "")
            row = Delivery.objects.create(society=flat.society, flat=flat, registered_by=actor, **values)
            audit("delivery_registered", row, actor, {"flat_id": flat.pk, "kind": row.kind})
            body = f"A {row.kind} delivery for flat {flat.number} needs your approval"
            announce("delivery_registered", row, "deliveryId", users, body, approval=True)
        return success_response(self.data_create, self.data(actor, row.pk), status.HTTP_201_CREATED)

    def move_extract(self, scope: TenantScope, actor, pk: int, entering: bool):
        with transaction.atomic():
            row = self.locked(Delivery.objects.for_scope(scope), pk)
            if entering and row.status in (Status.PENDING, Status.REJECTED):
                raise Conflict(Constants.gate_not_approved)
            if row.status != (Status.APPROVED if entering else Status.CHECKED_IN):
                raise Conflict(Constants.delivery_wrong_state)
            if entering:
                require_current(row)
                row.status, row.checked_in_at = Status.CHECKED_IN, timezone.now()
            else:
                row.status, row.checked_out_at = Status.CHECKED_OUT, timezone.now()
            row.save()
            event = "delivery_checked_in" if entering else "delivery_checked_out"
            audit(event, row, actor, {"status": row.status})
            announce(event, row, "deliveryId")
        return success_response(self.data_in if entering else self.data_out, self.data(actor, pk))

    def leave_extract(self, scope: TenantScope, actor, pk: int):
        """The guard keeps it for the flat. Nobody enters, so nobody has to approve."""
        with transaction.atomic():
            row = self.locked(Delivery.objects.for_scope(scope), pk)
            if row.status not in (Status.PENDING, Status.APPROVED):
                raise Conflict(Constants.delivery_wrong_state)
            row.status, row.left_at_gate_at = Status.LEFT_AT_GATE, timezone.now()
            row.save()
            audit("delivery_left_at_gate", row, actor, {"status": row.status})
            body = f"A {row.kind} delivery for flat {row.flat.number} is waiting at the gate"
            announce("delivery_left_at_gate", row, "deliveryId", viewers_of(row.flat_id), body)
        return success_response(self.data_left, self.data(actor, pk))

    def received_extract(self, params: ReceiveRequest, scope: TenantScope, actor, pk: int):
        """By someone of the flat, or by the gate on their behalf. Who it was is recorded."""
        gate = scope.restrict_to_permissions((Perm.visitor_register,))
        own = resident_visits(viewer_occupancies(actor, scope.society_ids))
        with transaction.atomic():
            queryset = Delivery.objects.for_scope(gate) | Delivery.objects.filter(own)
            row = self.locked(Delivery.objects.filter(pk__in=queryset.values("pk")), pk)
            if row.status not in (Status.CHECKED_IN, Status.CHECKED_OUT, Status.LEFT_AT_GATE):
                raise Conflict(Constants.delivery_wrong_state)
            if row.received_at:
                raise Conflict(Constants.delivery_received)
            # Someone of the flat is named as their society knows them; the gate has to say who.
            mine = viewer_occupancies(actor, scope.society_ids).filter(flat_id=row.flat_id).first()
            row.collected_by = params.collected_by or (mine.entered_name if mine else "")
            if not row.collected_by:
                raise ValidationError({"collected_by": Constants.collector_needed})
            row.received_by, row.received_at = actor, timezone.now()
            row.save()
            audit("delivery_received", row, actor, {"received_at": row.received_at, "collected_by": row.collected_by})
            announce("delivery_received", row, "deliveryId")
        return success_response(self.data_received, self.data(actor, pk))
