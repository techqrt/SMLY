"""Tells the admins when upkeep falls due, and every week while it stays undone."""
import logging

from celery import shared_task
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from smly_apps.access.holders import holders_of
from smly_apps.access.permission_registry import Perm
from smly_apps.assets.models import AssetMaintenance
from smly_apps.notifications.events import publish
from smly_apps.organizations.dates import today

logger = logging.getLogger(__name__)


def _due_again() -> Q:
    # An hour short of a week, so the daily run a week later is not just too early.
    return Q(reminded_at__isnull=True) | Q(reminded_at__lte=timezone.now() - timezone.timedelta(days=7, hours=-1))


def _remind(pk: int) -> bool:
    with transaction.atomic():
        row = (
            AssetMaintenance.objects.select_for_update(of=("self",), skip_locked=True)
            .select_related("asset", "society__organization")
            .filter(_due_again(), pk=pk, done_on__isnull=True, cancelled_at__isnull=True)
            .first()
        )
        if row is None or row.due_on > today(row.society):
            return False
        late = "Overdue: " if row.reminded_at else ""
        row.reminded_at = timezone.now()
        row.save(update_fields=["reminded_at", "updated_at"])
        # Strict: if the message cannot be stored, the job stays unreminded for the next run.
        publish(
            "asset_maintenance_due", {"assetId": row.asset_id, "societyId": row.society_id}, [],
            users=holders_of(row.society_id, Perm.asset_manage),
            title=f"{late}{row.asset.name}: {row.title}"[:150], body=f"Due on {row.due_on:%d %b %Y}",
            queue=False, strict=True,
        )
    return True


@shared_task
def remind_due_maintenance() -> int:
    waiting = AssetMaintenance.objects.filter(
        _due_again(), done_on__isnull=True, cancelled_at__isnull=True,
        asset__is_active=True, society__is_active=True,
        # A day's margin for societies ahead of UTC; each is then checked against its own date.
        due_on__lte=timezone.now().date() + timezone.timedelta(days=1),
    )
    sent = 0
    for pk in list(waiting.values_list("pk", flat=True)):
        try:
            sent += _remind(pk)
        except Exception:
            logger.exception("Could not remind of maintenance %s", pk)
    return sent
