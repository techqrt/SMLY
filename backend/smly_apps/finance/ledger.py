"""The only way a fund's balance changes. Call inside a transaction, with the fund locked."""
from datetime import date
from decimal import Decimal

from django.db.models import Sum
from django.http import Http404
from rest_framework.exceptions import ValidationError

from smly.constants import Constants
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.models import Fund, FundTransfer, LedgerEntry
from smly_apps.organizations.dates import past_date

LIMIT = Decimal("1000000000000")
EARLIEST = date(2000, 1, 1)


def lock_funds(scope: TenantScope, fund_ids: list) -> dict:
    """Locks in id order, so two transfers in opposite directions cannot deadlock."""
    funds = {fund.pk: fund for fund in Fund.objects.for_scope(scope).filter(pk__in=fund_ids)
             .select_for_update(no_key=True).order_by("pk")}
    if len(funds) != len(set(fund_ids)):
        raise Http404
    return funds


def require_held(fund: Fund, amount: Decimal, on: date) -> None:
    """Money out, dated by a person: the fund must have held it from that date until now.

    Call with the fund locked. A balance that is short today is left to `post` to refuse.
    """
    if fund.balance < amount:
        return
    later = fund.entries.filter(entry_date__gt=on).values("entry_date").annotate(total=Sum("amount"))
    balance = lowest = fund.balance
    for day in later.order_by("-entry_date"):
        balance -= day["total"]
        lowest = min(lowest, balance)
    if lowest < amount:
        raise Conflict(Constants.fund_short_then)


def book_date(society, value: date | None, field: str, fund: Fund) -> date:
    """A date money may be entered on: not ahead, not before 2000 or the fund's opening balance."""
    on = past_date(society, value, field)
    if on < EARLIEST:
        raise ValidationError({field: f"The date cannot be before {EARLIEST.year}"})
    opening = fund.entries.filter(
        entry_type=LedgerEntry.Type.OPENING, reverses__isnull=True, reversed_by__isnull=True
    )
    if opening.filter(entry_date__gt=on).exists():
        raise ValidationError({field: "The date cannot be before the fund's opening balance"})
    return on


def require_history(fund: Fund, changes: list) -> None:
    """Refuses a correction that would leave the fund short at the end of any day.

    `changes` are (date, amount) pairs about to be posted. Call with the fund locked.
    """
    moved: dict = {}
    for on, amount in changes:
        moved[on] = moved.get(on, 0) + amount
    totals = dict(fund.entries.values_list("entry_date").annotate(total=Sum("amount")))
    balance = change = Decimal("0")
    for day in sorted(set(totals) | set(moved)):
        balance += totals.get(day, 0)
        change += moved.get(day, 0)
        if change < 0 and balance + change < 0:
            raise Conflict(Constants.fund_short_then)


def post(
    fund: Fund,
    amount: Decimal,
    entry_type: str,
    entry_date: date,
    actor,
    description: str = "",
    transfer: FundTransfer | None = None,
    reverses: LedgerEntry | None = None,
) -> LedgerEntry:
    if not fund.is_active:
        raise Conflict(Constants.fund_inactive)
    balance = fund.balance + amount
    if balance < 0:
        raise Conflict(Constants.fund_short)
    if balance >= LIMIT:
        raise ValidationError({"amount": "The fund would be larger than can be stored"})
    fund.balance = balance
    fund.save(update_fields=["balance", "updated_at"])
    entry = LedgerEntry.objects.create(
        society=fund.society,
        fund=fund,
        amount=amount,
        balance_after=balance,
        entry_type=entry_type,
        entry_date=entry_date,
        description=description,
        transfer=transfer,
        reverses=reverses,
        created_by=actor,
    )
    record_audit(
        action="ledger_posted",
        entity=entry,
        actor=actor,
        organization_id=entry.organization_id,
        society_id=entry.society_id,
        new_values={"fund_id": fund.pk, "amount": amount, "balance_after": balance, "type": entry_type},
    )
    return entry
