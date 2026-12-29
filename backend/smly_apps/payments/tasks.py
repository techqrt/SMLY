"""Catches what the browser and the webhooks missed. Safe to run at any time."""
import logging

from celery import shared_task

from smly_apps.organizations.dates import today
from smly_apps.payments.models import GatewayAccount, Refund
from smly_apps.payments.service import open_since, recheck, reconcile_settlements, send_refund

logger = logging.getLogger(__name__)


@shared_task
def recheck_open_payments() -> None:
    for row in list(open_since().select_related("account")):
        try:
            recheck(row)
        except Exception:
            logger.exception("Could not re-check transaction %s", row.pk)
    for refund_id in list(Refund.objects.filter(status=Refund.Status.PENDING).values_list("pk", flat=True)):
        try:
            send_refund(refund_id)
        except Exception:
            logger.exception("Could not re-check refund %s", refund_id)


@shared_task
def reconcile_daily() -> None:
    for account in GatewayAccount.objects.select_related("society__organization"):
        try:
            now = today(account.society)
            months = [(now.year, now.month)]
            if now.day <= 5:
                months.append((now.year - 1, 12) if now.month == 1 else (now.year, now.month - 1))
            for year, month in months:
                for difference in reconcile_settlements(account, year, month)["differences"]:
                    logger.warning("Settlement difference in society %s: %s", account.society_id, difference)
        except Exception:
            logger.exception("Settlement check failed for society %s", account.society_id)
