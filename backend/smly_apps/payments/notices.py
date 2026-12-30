"""Messages about money that left the usual path, to the payer and to those who see payments."""
import logging

from django.db import transaction

from smly_apps.access.holders import holders_of
from smly_apps.access.permission_registry import Perm
from smly_apps.maintenance.models import Bill
from smly_apps.notifications.events import publish
from smly_apps.organizations.settings_registry import currency_of

logger = logging.getLogger(__name__)


def tell(event: str, row, text: str, amount, dedupe: str | None = None) -> None:
    """Call inside the transaction. `row` is the gateway transaction; `text` may use {money},
    {number} and {flat}."""
    try:
        # A savepoint: money is moving in the caller's transaction and must not be undone by this.
        with transaction.atomic():
            bill = Bill.objects.select_related("flat", "society__organization").get(pk=row.bill_id)
            body = text.format(money=f"{currency_of(bill.society)} {amount:.2f}", number=bill.number,
                               flat=bill.flat.number)
            data = {
                "societyId": bill.society_id, "billId": bill.pk, "transactionId": row.pk, "flatId": bill.flat_id,
                "number": bill.number, "flat": bill.flat.number, "amount": f"{amount:.2f}",
                "due": f"{bill.due_date:%d %b %Y}",
            }
            users = {row.payer_id, *holders_of(bill.society_id, Perm.payment_view)}
            publish(event, data, [], users=list(users), title="Payment", body=body, dedupe=dedupe)
    except Exception:
        logger.exception("Could not tell about transaction %s", row.pk)
