from django.db import transaction
from django.http import Http404
from rest_framework import status

from smly.constants import Constants
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.views.common import apply_changes
from smly_apps.parking.access import full_societies
from smly_apps.parking.models import ParkingAllocation, ParkingSlot
from smly_apps.units.views.common import lock_society

COLUMNS = {
    "id": "slotId",
    "society_id": "societyId",
    "number": "number",
    "slot_type": "slotType",
    "place": "place",
    "is_active": "isActive",
}


def _rows(ids: list, values: str = "") -> list:
    found = {r["id"]: r for r in ParkingSlot.objects.filter(pk__in=ids).values(*COLUMNS)}
    held = dict(
        ParkingAllocation.objects.filter(slot_id__in=ids, ended_at__isnull=True).values_list("slot_id", "pk")
    )
    data = map_rows([found[pk] for pk in ids], COLUMNS, values)
    if not values:
        for pk, row in zip(ids, data):
            row["allocationId"] = held.get(pk)
    return data


class SlotView:
    """`scope` is already narrowed to where the caller may view or manage."""

    data_get = "Data fetched successfully"
    data_create = "Slot created successfully"
    data_update = "Slot updated successfully"
    data_delete = "Slot deactivated successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope):
        queryset = apply_list_params(
            ParkingSlot.objects.filter(society_id__in=full_societies(scope)).order_by("number", "pk"),
            params, search_fields=("number", "place"),
        )
        found, meta = paginate(queryset.values_list("pk", flat=True), params)
        return success_response(self.data_get, {"data": _rows(found, params.values), **meta})

    def get_extract(self, scope: TenantScope, slot_id: int):
        if not ParkingSlot.objects.filter(pk=slot_id, society_id__in=full_societies(scope)).exists():
            raise Http404
        return success_response(self.data_get, _rows([slot_id])[0])

    def create_extract(self, params, scope: TenantScope, actor):
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            slot = ParkingSlot.objects.create(
                society=society, number=params.number, slot_type=params.slot_type, place=params.place
            )
            record_audit(
                action="parking_slot_created", entity=slot, actor=actor, new_values={"number": slot.number},
                organization_id=slot.organization_id, society_id=slot.society_id,
            )
        return success_response(self.data_create, _rows([slot.pk])[0], status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, slot_id: int, message: str = ""):
        with transaction.atomic():
            slot = ParkingSlot.objects.filter(pk=slot_id, society_id__in=scope.society_ids).first()
            if slot is None:
                raise Http404
            lock_society(scope, slot.society_id)
            slot.refresh_from_db()
            held = ParkingAllocation.objects.filter(slot=slot, ended_at__isnull=True)
            if changes.get("is_active") is False and held.exists():
                raise Conflict(Constants.parking_slot_held)
            if changes.get("slot_type", slot.slot_type) != slot.slot_type and held.exists():
                raise Conflict(Constants.slot_type_held)
            apply_changes(
                slot, changes, actor, "parking_slot_updated",
                organization_id=slot.organization_id, society_id=slot.society_id,
            )
        return success_response(message or self.data_update, _rows([slot.pk])[0])
