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
