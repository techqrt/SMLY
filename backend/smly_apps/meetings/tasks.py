"""Reminds the invited once, within a day of the meeting."""
import datetime as dt
import logging

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from smly_apps.meetings.models import Meeting
from smly_apps.meetings.notices import tell

logger = logging.getLogger(__name__)

AHEAD = dt.timedelta(hours=24)


def _remind(pk: int) -> bool:
    with transaction.atomic():
        meeting = (
            Meeting.objects.select_for_update(of=("self",), skip_locked=True, no_key=True)
            .select_related("society__organization")
            .filter(pk=pk, reminded_at__isnull=True, cancelled_at__isnull=True)
            .first()
        )
        now = timezone.now()
        if meeting is None or not now < meeting.starts_at <= now + AHEAD:
            return False
        meeting.reminded_at = now
        meeting.save(update_fields=["reminded_at", "updated_at"])
        # Strict: if the message cannot be stored, the meeting stays unreminded for the next run.
        tell(meeting, "reminder", "Reminder", strict=True)
    return True


@shared_task
def remind_meetings() -> int:
    now = timezone.now()
    waiting = Meeting.objects.filter(
        reminded_at__isnull=True, cancelled_at__isnull=True, starts_at__gt=now, starts_at__lte=now + AHEAD,
        society__is_active=True,
    )
    sent = 0
    for pk in list(waiting.values_list("pk", flat=True)):
        try:
            sent += _remind(pk)
        except Exception:
            logger.exception("Could not remind of meeting %s", pk)
    return sent
