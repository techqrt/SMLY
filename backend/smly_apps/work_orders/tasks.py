"""Once a day, chases what has been left: complaints in review and overdue work."""
import logging
from datetime import timedelta

from celery import shared_task
from django.db import transaction
from django.utils import timezone

from smly_apps.access.holders import holders_of
from smly_apps.access.permission_registry import Perm
from smly_apps.complaints.models import Complaint, ComplaintEvent
from smly_apps.notifications.events import publish
from smly_apps.organizations.dates import today
from smly_apps.organizations.models import Society
from smly_apps.work_orders.models import WorkOrder
from smly_apps.work_orders.views.common import DONE

logger = logging.getLogger(__name__)


def _remind(society: Society) -> int:
    on = today(society)
    day_ago = timezone.now() - timedelta(days=1)
    sent = 0
    # Those whose latest move to review is over a day old.
    fresh = ComplaintEvent.objects.filter(society=society, action="in_review", created_at__gt=day_ago)
    waiting = Complaint.objects.filter(society=society, status=Complaint.Status.IN_REVIEW).exclude(
        pk__in=fresh.values("complaint_id")
    )
    admins = holders_of(society.pk, Perm.complaint_manage)
    for row in waiting.order_by("pk"):
        publish(
            "complaint_review_due", {"complaintId": row.pk, "societyId": society.pk}, [], users=admins,
            title="Complaint waiting for review", body=row.title, dedupe=f"complaint-review:{row.pk}:{on}",
            queue=False, strict=True,
        )
        sent += 1
    late = WorkOrder.objects.filter(society=society, due_date__lt=on).exclude(status__in=DONE)
    managers = holders_of(society.pk, Perm.work_manage)
    for row in late.order_by("pk"):
        publish(
            "work_order_overdue", {"workOrderId": row.pk, "societyId": society.pk}, [], users=managers,
            title="Work order overdue", body=f"Due {row.due_date:%d %b %Y}: {row.title}",
            dedupe=f"work-overdue:{row.pk}:{on}", queue=False, strict=True,
        )
        sent += 1
    return sent


@shared_task
def remind_work() -> int:
    sent = 0
    for society in Society.objects.select_related("organization").filter(is_active=True):
        try:
            with transaction.atomic():
                sent += _remind(society)
        except Exception:
            # One society's bad data must not stop the others.
            logger.exception("Work reminders failed for society %s", society.pk)
    return sent
