"""The daily job. Safe to run again: bills and late fees are each made once."""
import logging

from celery import shared_task
from django.db import transaction

from smly_apps.maintenance.billing import apply_late_fees, generate, month_start
from smly_apps.maintenance.notices import tell_skipped
from smly_apps.maintenance.models import Bill, LateFee, MaintenancePlan
from smly_apps.maintenance.reminders import remind
from smly_apps.organizations.dates import today
from smly_apps.organizations.models import Society

logger = logging.getLogger(__name__)

OPEN = (Bill.Status.UNPAID, Bill.Status.PART_PAID)


def generate_due_bills(society_id: int) -> int:
    with transaction.atomic():
        society = Society.objects.select_for_update(no_key=True).get(pk=society_id)
        now = today(society)
        plans = list(
            MaintenancePlan.objects.filter(
                society=society, is_active=True, auto_generate=True,
                fund__is_active=True, issue_day__lte=now.day,
            ).order_by("pk")
        )
        result = generate(society, plans, month_start(now), rebill_cancelled=False)
        tell_skipped(society, month_start(now), result["skipped"])
        return result["created"]


def apply_due_late_fees(society_ids) -> dict:
    """Each bill in its own transaction, so a payment is never kept waiting for the whole run."""
    result = {"billsChecked": 0, "added": 0, "removed": 0}
    due = Bill.objects.filter(society_id__in=society_ids, status__in=OPEN).exclude(late_fee_type=LateFee.Type.NONE)
    for bill_id in list(due.order_by("pk").values_list("pk", flat=True)):
        with transaction.atomic():
            bill = Bill.objects.select_for_update(of=("self",), no_key=True).select_related("society__organization").get(pk=bill_id)
            added, removed = apply_late_fees(bill, today(bill.society))
        result["billsChecked"] += 1
        result["added"] += added
        result["removed"] += removed
    return result


@shared_task
def run_daily_billing() -> None:
    for society_id in list(Society.objects.filter(is_active=True).values_list("pk", flat=True)):
        try:
            generate_due_bills(society_id)
            apply_due_late_fees([society_id])
        except Exception:
            # One society's bad data must not stop the others.
            logger.exception("Daily billing failed for society %s", society_id)


@shared_task
def send_due_reminders() -> None:
    for society_id in list(Society.objects.filter(is_active=True).values_list("pk", flat=True)):
        try:
            with transaction.atomic():
                remind(Society.objects.select_related("organization").get(pk=society_id))
        except Exception:
            logger.exception("Due reminders failed for society %s", society_id)
