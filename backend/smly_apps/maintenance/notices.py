"""Messages about money, to those who can see the bill."""
import logging

from django.db import transaction

from smly_apps.notifications.events import publish
from smly_apps.organizations.settings_registry import currency_of
from smly_apps.residents.models import Occupancy

Relation = Occupancy.Relation
logger = logging.getLogger(__name__)


def _sees(occupancy: Occupancy, period) -> bool:
    """The rule of `access.resident_filter`, from the bill's side."""
    basis = occupancy
    if occupancy.relation == Relation.FAMILY:
        basis = occupancy.sponsor
        if not occupancy.can_pay_bills or basis.end_date is not None:
            return False
    return basis.relation != Relation.TENANT or period >= basis.start_date.replace(day=1)


def payers_of(bill) -> list:
    rows = Occupancy.objects.filter(
        flat_id=bill.flat_id, end_date__isnull=True, resident__is_active=True
    ).select_related("sponsor", "resident")
    return [row.resident.user_id for row in rows if _sees(row, bill.period)]


def tell_payers(event: str, bill, text: str, amount, **options) -> None:
    """Call inside the transaction. `text` may use {number}, {flat}, {money} and {due}."""
    try:
        # A savepoint: money is moving in the caller's transaction and must not be undone by this.
        with transaction.atomic():
            body = text.format(
                number=bill.number, flat=bill.flat.number, due=f"{bill.due_date:%d %b %Y}",
                money=f"{currency_of(bill.society)} {amount:.2f}",
            )
            data = {
                "billId": bill.pk, "societyId": bill.society_id, "flatId": bill.flat_id,
                # For message templates.
                "number": bill.number, "flat": bill.flat.number, "amount": f"{amount:.2f}",
                "due": f"{bill.due_date:%d %b %Y}",
            }
            publish(event, data, [], users=payers_of(bill), title="Maintenance", body=body, **options)
    except Exception:
        logger.exception("Could not tell the payers of bill %s", bill.pk)


def bill_issued(bill, **options) -> None:
    tell_payers("bill_issued", bill, "Bill {number} for flat {flat}: {money}, due {due}", bill.total, **options)


def payment_received(bill, amount) -> None:
    tell_payers("payment_received", bill, "{money} received for bill {number}, flat {flat}", amount)
