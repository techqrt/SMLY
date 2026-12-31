"""What leaving a job does to the duty roster. Kept apart so `staff` can import it."""
from django.utils import timezone

from smly_apps.audit.writer import record_audit
from smly_apps.security.models import GuardShift


def cancel_future_shifts(staff, actor) -> None:
    """Call inside a transaction with the society lock."""
    now = timezone.now()
    ahead = GuardShift.objects.filter(
        staff=staff, starts_at__gt=now, cancelled_at__isnull=True, checked_in_at__isnull=True
    )
    ids = list(ahead.values_list("pk", flat=True))
    if not ids:
        return
    ahead.update(cancelled_at=now, updated_at=now)
    record_audit(
        action="shifts_cancelled", entity=staff, actor=actor, new_values={"shift_ids": ids},
        organization_id=staff.organization_id, society_id=staff.society_id,
    )


def close_open_shifts(staff, actor) -> None:
    """A guard who is removed can no longer check out. Call inside a transaction with the society lock."""
    now = timezone.now()
    for shift in GuardShift.objects.filter(
        staff=staff, cancelled_at__isnull=True, checked_in_at__isnull=False, checked_out_at__isnull=True
    ).select_for_update(of=("self",)):
        shift.checked_out_at = max(shift.checked_in_at, min(now, shift.ends_at))
        shift.save(update_fields=["checked_out_at", "updated_at"])
        record_audit(
            action="shift_closed_on_removal", entity=shift, actor=actor,
            new_values={"checked_out_at": shift.checked_out_at},
            organization_id=shift.organization_id, society_id=shift.society_id,
        )
