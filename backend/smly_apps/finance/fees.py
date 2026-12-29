"""Razorpay's fee, once the settlement report gives it, becomes an expense of the fund that was paid."""
import logging

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from smly_apps.common.exceptions import Conflict
from smly_apps.finance.ledger import post
from smly_apps.finance.models import Expense, ExpenseCategory, Fund, LedgerEntry
from smly_apps.organizations.dates import today
from smly_apps.organizations.models import Society
from smly_apps.payments.models import GatewayTransaction

logger = logging.getLogger(__name__)

FEE_CATEGORY = "Payment gateway fees"


def book_pending_fees(society: Society) -> int:
    booked = 0
    pending = GatewayTransaction.objects.filter(society=society, fee__gt=0, fee_expense__isnull=True)
    for pk in list(pending.order_by("pk").values_list("pk", flat=True)):
        try:
            booked += _book(society.pk, pk)
        except Conflict:
            # The fund cannot cover it yet; the next run tries again.
            logger.warning("Fee of transaction %s is not booked: the fund cannot take it", pk)
    return booked


def _book(society_id: int, transaction_id: int) -> int:
    with transaction.atomic():
        society = Society.objects.select_for_update(no_key=True).get(pk=society_id)
        row = GatewayTransaction.objects.select_related("bill").get(pk=transaction_id)
        if Expense.objects.filter(gateway_transaction=row).exists():
            return 0
        category = ExpenseCategory.objects.filter(society=society, name__iexact=FEE_CATEGORY).first()
        category = category or ExpenseCategory.objects.create(society=society, name=FEE_CATEGORY)
        fund = Fund.objects.select_for_update(no_key=True).select_related("society").get(pk=row.bill.fund_id)
        on = today(society)
        entry = post(fund, -row.fee, LedgerEntry.Type.EXPENSE, on, None, f"Gateway fee, {row.payment_id}")
        number = (Expense.objects.filter(society=society).aggregate(last=Max("number"))["last"] or 0) + 1
        Expense.objects.create(
            society=society, number=number, category=category, fund=fund, amount=row.fee, expense_date=on,
            vendor="Razorpay", description=f"Payment gateway fee for {row.payment_id}",
            reference=row.settlement_id, status=Expense.Status.APPROVED, decided_at=timezone.now(),
            ledger_entry=entry, gateway_transaction=row,
        )
    return 1
