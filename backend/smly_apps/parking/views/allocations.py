from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework import status

from smly.constants import Constants
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.names import shown_names
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.gate_operations.views.resident_vehicles import valid_passes
from smly_apps.organizations.dates import past_date
from smly_apps.parking.access import full_societies, visible_allocations
from smly_apps.parking.models import ParkingAllocation, ParkingSlot, fits
from smly_apps.units.models import Flat
from smly_apps.units.views.common import lock_society

COLUMNS = {
    "id": "allocationId",
    "society_id": "societyId",
    "slot_id": "slotId",
    "slot__number": "slotNumber",
    "slot__slot_type": "slotType",
    "slot__place": "place",
    "flat_id": "flatId",
    "flat__number": "flatNumber",
    "vehicle_id": "residentVehicleId",
    "vehicle__plate": "plate",
    "starts_on": "startsOn",
    "ended_at": "endedAt",
}
# Residents never see account names (ADR 035).
STAFF_COLUMNS = {**COLUMNS, "allocated_by__name": "allocatedBy"}


def _rows(ids: list, scope: TenantScope, values: str = "") -> list:
    full = full_societies(scope)
    fields = [column for column in STAFF_COLUMNS if column != "allocated_by__name"]
    found = {r["id"]: r for r in ParkingAllocation.objects.filter(pk__in=ids).values(*fields, "allocated_by_id")}
    shown_names([row for row in found.values() if row["society_id"] in full], ("allocated_by",))
    vehicles = [row["vehicle_id"] for row in found.values() if row["vehicle_id"]]
    # A vehicle whose owner has moved out, or that was removed, is no longer shown.
    current = set(valid_passes().filter(pk__in=vehicles).values_list("pk", flat=True))
    result = []
    for pk in ids:
        row = found[pk]
        if row["vehicle_id"] not in current and row["ended_at"] is None:
            row["vehicle_id"] = row["vehicle__plate"] = None
        columns = STAFF_COLUMNS if row["society_id"] in full else COLUMNS
        result.append(map_rows([{name: row[name] for name in columns}], columns, values)[0])
    return result


def _vehicle(flat_id: int, slot: ParkingSlot, vehicle_id: int | None, ignore: int | None = None):
    """The flat's own registered vehicle that fits the slot and has no other one, or none."""
    if vehicle_id is None:
        return None
    row = valid_passes().filter(pk=vehicle_id, flat_id=flat_id).first()
    if row is None:
        raise Http404
    if not fits(row.vehicle_type, slot.slot_type):
        raise Conflict(Constants.vehicle_slot_type)
    held = ParkingAllocation.objects.filter(vehicle=row, ended_at__isnull=True).exclude(pk=ignore)
    if held.exists():
        raise Conflict(Constants.vehicle_has_slot)
    return row


def _audit(action: str, row: ParkingAllocation, actor) -> None:
    record_audit(
        action=action, entity=row, actor=actor,
        new_values={"slot_id": row.slot_id, "flat_id": row.flat_id, "vehicle_id": row.vehicle_id},
        organization_id=row.organization_id, society_id=row.society_id,
    )


class AllocationView:
    data_get = "Data fetched successfully"
    data_create = "Slot allocated"
    data_update = "Allocation updated"
    data_end = "Allocation ended"

    def get_all_extract(self, params: GetAll, scope: TenantScope, user):
        queryset = apply_list_params(
            visible_allocations(scope, user).order_by("-created_at", "-pk"),
            params, search_fields=("slot__number", "flat__number"),
        )
        found, meta = paginate(queryset.values_list("pk", flat=True), params)
        return success_response(self.data_get, {"data": _rows(found, scope, params.values), **meta})

    def get_extract(self, scope: TenantScope, user, allocation_id: int):
        if not visible_allocations(scope, user).filter(pk=allocation_id).exists():
            raise Http404
        return success_response(self.data_get, _rows([allocation_id], scope)[0])

    def create_extract(self, params, scope: TenantScope, actor):
        """`scope` is narrowed to who may manage."""
        with transaction.atomic():
            slot = ParkingSlot.objects.filter(pk=params.slot_id, society_id__in=scope.society_ids).first()
            if slot is None:
                raise Http404
            society = lock_society(scope, slot.society_id)
            slot.refresh_from_db()
            flat = Flat.objects.filter(pk=params.flat_id, society=society).first()
            if flat is None:
                raise Http404
            if not slot.is_active:
                raise Conflict(Constants.parking_slot_inactive)
            if not flat.is_active:
                raise Conflict(Constants.flat_inactive)
            if ParkingAllocation.objects.filter(slot=slot, ended_at__isnull=True).exists():
                raise Conflict(Constants.parking_slot_held)
            row = ParkingAllocation.objects.create(
                society=society, slot=slot, flat=flat, vehicle=_vehicle(flat.pk, slot, params.resident_vehicle_id),
                starts_on=past_date(society, params.starts_on, "starts_on"), allocated_by=actor,
            )
            _audit("parking_allocated", row, actor)
        return success_response(self.data_create, _rows([row.pk], scope)[0], status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, allocation_id: int):
        with transaction.atomic():
            row = self._current(scope, allocation_id)
            row.vehicle = _vehicle(row.flat_id, row.slot, changes["resident_vehicle_id"], ignore=row.pk)
            row.save(update_fields=["vehicle", "updated_at"])
            _audit("parking_allocation_updated", row, actor)
        return success_response(self.data_update, _rows([row.pk], scope)[0])

    def end_extract(self, scope: TenantScope, actor, allocation_id: int):
        with transaction.atomic():
            row = self._current(scope, allocation_id)
            row.ended_at, row.ended_by = timezone.now(), actor
            row.save(update_fields=["ended_at", "ended_by", "updated_at"])
            _audit("parking_allocation_ended", row, actor)
        return success_response(self.data_end, _rows([row.pk], scope)[0])

    @staticmethod
    def _current(scope: TenantScope, allocation_id: int) -> ParkingAllocation:
        found = ParkingAllocation.objects.filter(pk=allocation_id, society_id__in=scope.society_ids).first()
        if found is None:
            raise Http404
        lock_society(scope, found.society_id)
        locked = ParkingAllocation.objects.select_for_update(of=("self",)).select_related("society", "slot")
        row = locked.get(pk=found.pk)
        if row.ended_at:
            raise Conflict(Constants.parking_allocation_ended)
        return row
