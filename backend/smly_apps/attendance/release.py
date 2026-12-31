"""When a household moves out, its workers are no longer the flat's. Call inside the transaction."""
from django.utils import timezone

from smly_apps.attendance.models import StaffAttendance, WorkerFlat
from smly_apps.audit.writer import record_audit
from smly_apps.residents.models import Occupancy


def release_empty_flat(flat_id: int) -> None:
    if Occupancy.objects.filter(flat_id=flat_id, end_date__isnull=True, lives_here=True).exists():
        return
    WorkerFlat.objects.filter(flat_id=flat_id, ended_at__isnull=True).update(ended_at=timezone.now())


def close_staff_attendance(staff, actor) -> None:
    """Someone who leaves the job is no longer inside. Call inside a transaction."""
    for row in StaffAttendance.objects.filter(
        staff=staff, out_at__isnull=True, cancelled_at__isnull=True
    ).select_for_update(of=("self",), no_key=True):
        row.out_at, row.marked_out_by = max(row.in_at, timezone.now()), actor
        row.save(update_fields=["out_at", "marked_out_by", "updated_at"])
        record_audit(
            action="attendance_closed_on_removal", entity=row, actor=actor,
            new_values={"out_at": row.out_at.isoformat()},
            organization_id=row.organization_id, society_id=row.society_id,
        )
