from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError

from smly_apps.attendance.access import STAFF, managed, open_societies, recorded
from smly_apps.attendance.models import StaffAttendance
from smly_apps.attendance.views.workers import left_at
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.dates import local_time, today, zone_of
from smly_apps.staff.models import Staff

COLUMNS = {
    "id": "attendanceId",
    "society_id": "societyId",
    "staff_id": "staffId",
    "staff__name": "name",
    "staff__staff_type": "staffType",
    "day": "day",
    "in_at": "inAt",
    "out_at": "outAt",
}


def _societies(scope: TenantScope) -> set:
    return open_societies(managed(scope) | recorded(scope), STAFF)


class StaffAttendanceView:
    data_get = "Data fetched successfully"
    data_in = "Marked in"
    data_out = "Marked out"
    data_cancel = "Entry cancelled"
    data_correct = "Entry corrected"

    def roster_extract(self, scope: TenantScope, society_id: int):
        """Who the gate can mark: employed staff other than guards, and whether they are in."""
        if society_id not in managed(scope) | recorded(scope):
            raise Http404
        open_societies({society_id}, STAFF)
        inside = set(
            StaffAttendance.objects.filter(society_id=society_id, out_at__isnull=True, cancelled_at__isnull=True)
            .values_list("staff_id", flat=True)
        )
        people = (
            Staff.objects.filter(society_id=society_id, left_on__isnull=True)
            .exclude(staff_type=Staff.Type.GUARD).order_by("name", "pk")
        )
        data = [
            {"staffId": pk, "name": name, "staffType": kind, "inside": pk in inside}
            for pk, name, kind in people.values_list("pk", "name", "staff_type")
        ]
        return success_response(self.data_get, data)

    def get_all_extract(self, params: GetAll, scope: TenantScope):
        queryset = apply_list_params(
            StaffAttendance.objects.filter(society_id__in=_societies(scope), cancelled_at__isnull=True).order_by("-in_at", "-pk"),
            params, search_fields=("staff__name",), date_field="day",
        )
        found, meta = paginate(queryset.values(*COLUMNS), params)
        return success_response(self.data_get, {"data": map_rows(found, COLUMNS, params.values), **meta})

    def mark_in_extract(self, params: dict, scope: TenantScope, actor):
        with transaction.atomic():
            staff = (
                Staff.objects.select_for_update(of=("self",), no_key=True).select_related("society__organization")
                .filter(society_id__in=_societies(scope), pk=params["staff_id"]).first()
            )
            if staff is None:
                raise Http404
            if staff.staff_type == Staff.Type.GUARD:
                raise ValidationError({"staff_id": "Guards check in to their shifts"})
            if staff.left_on:
                raise Conflict("This person no longer works here")
            if StaffAttendance.objects.filter(staff=staff, out_at__isnull=True, cancelled_at__isnull=True).exists():
                raise Conflict("This person is already marked in")
            row = StaffAttendance.objects.create(
                society=staff.society, staff=staff, day=today(staff.society), in_at=timezone.now(),
                marked_in_by=actor,
            )
            self._audit("staff_marked_in", row, actor)
        return success_response(self.data_in, self._data(row), status.HTTP_201_CREATED)

    def mark_out_extract(self, params: dict, scope: TenantScope, actor, attendance_id: int):
        with transaction.atomic():
            # Open even when the feature is switched off: someone inside must be able to leave.
            row = self._locked(managed(scope) | recorded(scope), attendance_id)
            if row.out_at:
                raise Conflict("This person is already marked out")
            row.out_at = left_at(row, params["out_at"], row.society)
            row.marked_out_by = actor
            row.save(update_fields=["out_at", "marked_out_by", "updated_at"])
            self._audit("staff_marked_out", row, actor, {"out_at": row.out_at.isoformat()})
        return success_response(self.data_out, self._data(row))

    def cancel_extract(self, scope: TenantScope, actor, attendance_id: int):
        with transaction.atomic():
            row = self._locked(managed(scope) | recorded(scope), attendance_id)
            own_mistake = row.marked_in_by_id == actor.pk and row.out_at is None
            if row.society_id not in managed(scope) and not own_mistake:
                raise PermissionDenied("Only an admin can cancel this entry")
            row.cancelled_at, row.cancelled_by = timezone.now(), actor
            row.save(update_fields=["cancelled_at", "cancelled_by", "updated_at"])
            self._audit("staff_attendance_cancelled", row, actor)
        return success_response(self.data_cancel, self._data(row))

    def correct_extract(self, changes: dict, scope: TenantScope, actor, attendance_id: int):
        with transaction.atomic():
            found = StaffAttendance.objects.filter(society_id__in=managed(scope), pk=attendance_id).first()
            if found is None:
                raise Http404
            # The staff lock first, as for marking in, so two open entries cannot appear.
            staff = Staff.objects.select_for_update(no_key=True).get(pk=found.staff_id)
            row = self._locked(managed(scope), attendance_id)
            zone_society = row.society
            in_at = local_time(changes.get("in_at"), zone_society) or row.in_at
            out_at = local_time(changes["out_at"], zone_society) if "out_at" in changes else row.out_at
            now = timezone.now()
            if in_at > now:
                raise ValidationError({"in_at": "The time cannot be in the future"})
            if out_at and not in_at <= out_at <= now:
                raise ValidationError({"out_at": "Give a time after they came in and not in the future"})
            if out_at is None and row.out_at:
                others = StaffAttendance.objects.filter(
                    staff=staff, out_at__isnull=True, cancelled_at__isnull=True
                )
                if staff.left_on or others.exists():
                    raise Conflict("This person cannot be marked in again")
            before = {"in_at": row.in_at.isoformat(), "out_at": row.out_at and row.out_at.isoformat()}
            row.in_at, row.out_at = in_at, out_at
            row.day = in_at.astimezone(zone_of(zone_society)).date()
            row.marked_out_by = actor if out_at else None
            row.save(update_fields=["in_at", "out_at", "day", "marked_out_by", "updated_at"])
            record_audit(
                action="staff_attendance_corrected", entity=row, actor=actor, old_values=before,
                new_values={"in_at": in_at.isoformat(), "out_at": out_at and out_at.isoformat()},
                organization_id=row.organization_id, society_id=row.society_id,
            )
        return success_response(self.data_correct, self._data(row))

    @staticmethod
    def _locked(society_ids, attendance_id: int) -> StaffAttendance:
        """Call inside a transaction."""
        row = (
            StaffAttendance.objects.select_for_update(of=("self",), no_key=True)
            .select_related("society__organization")
            .filter(society_id__in=society_ids, pk=attendance_id).first()
        )
        if row is None:
            raise Http404
        if row.cancelled_at:
            raise Conflict("This entry is cancelled")
        return row

    @staticmethod
    def _audit(action: str, row: StaffAttendance, actor, values: dict | None = None) -> None:
        record_audit(
            action=action, entity=row, actor=actor, new_values={"staff_id": row.staff_id, **(values or {})},
            organization_id=row.organization_id, society_id=row.society_id,
        )

    @staticmethod
    def _data(row: StaffAttendance) -> dict:
        return map_rows(list(StaffAttendance.objects.filter(pk=row.pk).values(*COLUMNS)), COLUMNS)[0]
