"""How bills are worked out: amounts, numbers, late fees and monthly generation."""
import calendar
import datetime as dt
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Max
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from smly_apps.audit.writer import record_audit
from smly_apps.maintenance.models import (
    Bill,
    BillAdjustment,
    BillLine,
    BillPenalty,
    LateFee,
    MaintenancePlan,
    PlanCharge,
)
from smly_apps.maintenance.notices import bill_issued
from smly_apps.organizations.dates import today, zone_of
from smly_apps.organizations.models import Society
from smly_apps.payments.models import Refund
from smly_apps.units.models import Flat

ZERO = Decimal("0.00")
MAX_PENALTIES = 120
LARGEST_BILL = Decimal("10000000000")
EARLIEST = dt.date(2000, 1, 1)
LATE_FEE_FIELDS = ("late_fee_type", "late_fee_value", "late_fee_repeat", "grace_days")


def round_money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def month_start(day: dt.date) -> dt.date:
    return day.replace(day=1)


def add_months(day: dt.date, months: int) -> dt.date:
    year, month = divmod(day.month - 1 + months, 12)
    year, month = day.year + year, month + 1
    return dt.date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


def check_due_date(society: Society, value: dt.date) -> None:
    if not EARLIEST <= value <= add_months(today(society), 12):
        raise ValidationError({"due_date": "Give a date from 2000 to one year ahead"})


def next_number(society: Society) -> int:
    """Call with the society row locked."""
    return (Bill.objects.filter(society=society).aggregate(last=Max("number"))["last"] or 0) + 1


def fee_dates(bill: Bill, on: dt.date) -> list:
    """The days, up to `on`, on which a late fee falls due."""
    if bill.late_fee_type == LateFee.Type.NONE:
        return []
    first = bill.due_date + dt.timedelta(days=bill.grace_days + 1)
    limit = MAX_PENALTIES if bill.late_fee_repeat == LateFee.Repeat.MONTHLY else 1
    dates = []
    while len(dates) < limit and (day := add_months(first, len(dates))) <= on:
        dates.append(day)
    return dates


def _expected_fees(bill: Bill, on: dt.date) -> dict:
    """sequence: (amount, day). Payments go to charges first, and a fee never earns a fee."""
    payments = list(bill.payments.filter(reversed_at__isnull=True))
    adjustments = list(bill.adjustments.exclude(kind=BillAdjustment.Kind.LATE_FEE_WAIVER))
    zone = zone_of(bill.society)
    refunds = list(
        Refund.objects.filter(transaction__bill=bill, from_unapplied=False).exclude(status=Refund.Status.FAILED)
    )
    expected = {}
    for sequence, day in enumerate(fee_dates(bill, on), start=1):
        # A reduction corrects the bill from the start; an added charge counts from when it was added.
        adjusted = sum(
            (a.amount for a in adjustments if a.amount < 0 or a.created_at.astimezone(zone).date() < day), ZERO
        )
        unpaid = bill.charges_total + adjusted - sum((p.amount for p in payments if p.paid_on < day), ZERO)
        unpaid += sum((r.amount for r in refunds if r.created_at.astimezone(zone).date() < day), ZERO)
        if unpaid <= 0:
            continue
        if bill.late_fee_type == LateFee.Type.FIXED:
            amount = bill.late_fee_value
        else:
            amount = round_money(unpaid * bill.late_fee_value / 100)
        if amount > 0:
            expected[sequence] = (amount, day)
    return expected


def apply_late_fees(bill: Bill, on: dt.date, actor=None) -> tuple:
    """Brings the fees on a locked bill up to date and saves it. Returns (added, removed).

    A fee is lowered or removed only while what was already paid, or waived, stays covered.
    """
    added = removed = 0
    if bill.status != Bill.Status.CANCELLED:
        expected = _expected_fees(bill, on)
        current = {penalty.sequence: penalty for penalty in bill.penalties.all()}
        live = {seq: p.amount for seq, p in current.items() if p.removed_at is None}
        wanted = {seq: amount for seq, (amount, _) in expected.items()}
        waived = -sum(
            (a.amount for a in bill.adjustments.filter(kind=BillAdjustment.Kind.LATE_FEE_WAIVER)), ZERO
        )
        total = sum(wanted.values(), ZERO)
        if total < waived or bill.charges_total + total + bill.adjustment_total < bill.paid_total:
            wanted = {seq: max(wanted.get(seq, ZERO), live.get(seq, ZERO)) for seq in {*wanted, *live}}
        for sequence in sorted({*wanted, *live}):
            amount, penalty = wanted.get(sequence), current.get(sequence)
            if amount == live.get(sequence):
                continue
            if amount is None:
                penalty.removed_at = timezone.now()
                removed += 1
            elif penalty is None:
                penalty = BillPenalty(
                    society=bill.society, bill=bill, sequence=sequence,
                    amount=amount, applied_on=expected[sequence][1],
                )
                added += 1
            else:
                added += penalty.removed_at is not None
                penalty.amount, penalty.removed_at = amount, None
                if sequence in expected:
                    penalty.applied_on = expected[sequence][1]
            penalty.save()
        new_total = sum(wanted.values(), ZERO)
        if new_total != bill.penalty_total:
            record_audit(
                action="late_fees_changed", entity=bill, actor=actor,
                organization_id=bill.organization_id, society_id=bill.society_id,
                old_values={"penalty_total": bill.penalty_total}, new_values={"penalty_total": new_total},
            )
            bill.penalty_total = new_total
    bill.refresh_status()
    bill.save()
    return added, removed


def plan_flats(plan: MaintenancePlan):
    flats = Flat.objects.filter(society_id=plan.society_id, is_active=True)
    if plan.applies_to == MaintenancePlan.AppliesTo.FLAT_TYPES:
        flats = flats.filter(flat_type__in=plan.flat_types)
    elif plan.applies_to == MaintenancePlan.AppliesTo.FLATS:
        flats = flats.filter(pk__in=plan.flats.values("pk"))
    return flats.order_by("pk")


def _lines(flat: Flat, charges: list) -> list | None:
    """None when a charge is by area and the flat has none."""
    lines = []
    for charge in charges:
        quantity = Decimal("1.00")
        if charge.basis == PlanCharge.Basis.PER_SQFT:
            if not flat.area_sqft:
                return None
            quantity = flat.area_sqft
        lines.append((charge, quantity, round_money(charge.rate * quantity)))
    return lines


def generate(
    society: Society,
    plans: list,
    period: dt.date,
    actor=None,
    dry_run: bool = False,
    rebill_cancelled: bool = False,
) -> dict:
    """Bills every eligible flat once per plan and month. Call with the society row locked.

    A cancelled bill stays cancelled unless `rebill_cancelled` is asked for.
    """
    issue_date = today(society)
    number = next_number(society)
    result = {"created": 0, "alreadyBilled": 0, "cancelledEarlier": 0, "total": ZERO, "skipped": []}
    for plan in plans:
        charges = list(plan.charges.select_related("category").order_by("pk"))
        earlier = Bill.objects.filter(plan=plan, period=period)
        billed = set(earlier.exclude(status=Bill.Status.CANCELLED).values_list("flat_id", flat=True))
        cancelled = set(earlier.filter(status=Bill.Status.CANCELLED).values_list("flat_id", flat=True)) - billed
        bills, lines_by_bill = [], []
        for flat in plan_flats(plan):
            if flat.pk in billed:
                result["alreadyBilled"] += 1
                continue
            if flat.pk in cancelled:
                result["cancelledEarlier"] += 1
                if not rebill_cancelled:
                    continue
            lines = _lines(flat, charges)
            total = sum((amount for _, _, amount in lines or []), ZERO)
            if total <= 0 or total >= LARGEST_BILL:
                reason = "No area recorded" if lines is None else "Nothing to charge" if total <= 0 else "Too large"
                result["skipped"].append(
                    {"flatId": flat.pk, "flatNumber": flat.number, "planId": plan.pk, "reason": reason}
                )
                continue
            bills.append(
                Bill(
                    organization_id=society.organization_id, society=society, number=number, flat=flat,
                    plan=plan, fund_id=plan.fund_id, period=period, issue_date=issue_date,
                    due_date=issue_date + dt.timedelta(days=plan.due_days), charges_total=total,
                    created_by=actor, **{field: getattr(plan, field) for field in LATE_FEE_FIELDS},
                )
            )
            lines_by_bill.append(lines)
            number += 1
            result["created"] += 1
            result["total"] += total
        if dry_run or not bills:
            continue
        Bill.objects.bulk_create(bills, batch_size=500)
        BillLine.objects.bulk_create(
            [
                BillLine(
                    organization_id=society.organization_id, society=society, bill=bill,
                    category=charge.category, description=charge.category.name, basis=charge.basis,
                    rate=charge.rate, quantity=quantity, amount=amount,
                )
                for bill, lines in zip(bills, lines_by_bill)
                for charge, quantity, amount in lines
            ],
            batch_size=1000,
        )
        for bill in bills:
            bill_issued(bill, queue=False)
        record_audit(
            action="bills_generated", entity=plan, actor=actor,
            organization_id=society.organization_id, society_id=society.pk,
            new_values={
                "period": period.isoformat(), "count": len(bills),
                "first_number": bills[0].number, "last_number": bills[-1].number,
            },
        )
    return result
