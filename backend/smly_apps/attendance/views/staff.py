from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError

from smly_apps.attendance.access import STAFF, managed, open_societies, recorded
from smly_apps.attendance.models import StaffAttendance
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.dates import today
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

    def roster_extract(self, scope: TenantScope, society_id: int):
        """Who the gate can mark: employed staff other than guards, and whether they are in."""
        if society_id not in managed(scope) | recorded(scope):
            raise Http404
        open_societies({society_id}, STAFF)
        inside = set(
            StaffAttendance.objects.filter(society_id=society_id, out_at__isnull=True)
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
            StaffAttendance.objects.filter(society_id__in=_societies(scope)).order_by("-in_at", "-pk"),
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
            if StaffAttendance.objects.filter(staff=staff, out_at__isnull=True).exists():
                raise Conflict("This person is already marked in")
            row = StaffAttendance.objects.create(
                society=staff.society, staff=staff, day=today(staff.society), in_at=timezone.now(),
                marked_in_by=actor,
            )
            self._audit("staff_marked_in", row, actor)
        return success_response(self.data_in, self._data(row), status.HTTP_201_CREATED)

    def mark_out_extract(self, scope: TenantScope, actor, attendance_id: int):
        with transaction.atomic():
            row = (
                StaffAttendance.objects.select_for_update(no_key=True)
                .filter(society_id__in=_societies(scope), pk=attendance_id).first()
            )
            if row is None:
                raise Http404
            if row.out_at:
                raise Conflict("This person is already marked out")
            row.out_at, row.marked_out_by = timezone.now(), actor
            row.save(update_fields=["out_at", "marked_out_by", "updated_at"])
            self._audit("staff_marked_out", row, actor)
        return success_response(self.data_out, self._data(row))

    @staticmethod
    def _audit(action: str, row: StaffAttendance, actor) -> None:
        record_audit(
            action=action, entity=row, actor=actor, new_values={"staff_id": row.staff_id},
            organization_id=row.organization_id, society_id=row.society_id,
        )

    @staticmethod
    def _data(row: StaffAttendance) -> dict:
        return map_rows(list(StaffAttendance.objects.filter(pk=row.pk).values(*COLUMNS)), COLUMNS)[0]
