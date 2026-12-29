from django.db.models import QuerySet
from django.http import Http404
from rest_framework.exceptions import ValidationError

from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.views.common import money_rows
from smly_apps.maintenance.models import Bill, BillAdjustment, BillPayment, BillPenalty
from smly_apps.organizations.dates import today
from smly_apps.organizations.models import Society

BILL_COLUMNS = {
    "id": "billId",
    "society_id": "societyId",
    "number": "number",
    "flat_id": "flatId",
    "flat__number": "flatNumber",
    "plan_id": "planId",
    "fund_id": "fundId",
    "period": "period",
    "issue_date": "issueDate",
    "due_date": "dueDate",
    "charges_total": "chargesTotal",
    "penalty_total": "penaltyTotal",
    "adjustment_total": "adjustmentTotal",
    "paid_total": "paidTotal",
    "status": "status",
    "notes": "notes",
}
PAYMENT_COLUMNS = {
    "id": "paymentId",
    "society_id": "societyId",
    "bill_id": "billId",
    "bill__number": "billNumber",
    "bill__flat_id": "flatId",
    "amount": "amount",
    "refunded_amount": "refundedAmount",
    "paid_on": "paidOn",
    "method": "method",
    "reference": "reference",
    "received_by__name": "receivedBy",
    "reversed_at": "reversedAt",
    "reversal_reason": "reversalReason",
    "created_at": "createdAt",
}
PENALTY_COLUMNS = {
    "id": "penaltyId",
    "society_id": "societyId",
    "bill_id": "billId",
    "bill__number": "billNumber",
    "amount": "amount",
    "applied_on": "appliedOn",
    "removed_at": "removedAt",
}
ADJUSTMENT_COLUMNS = {
    "id": "adjustmentId",
    "society_id": "societyId",
    "bill_id": "billId",
    "bill__number": "billNumber",
    "amount": "amount",
    "kind": "kind",
    "reason": "reason",
    "created_by__name": "createdBy",
    "created_at": "createdAt",
}


def find(model, scope: TenantScope, pk: int):
    """A row of another society is simply not there."""
    row = model.objects.for_scope(scope).filter(pk=pk).first()
    if row is None:
        raise Http404
    return row


def lock_bill(scope: TenantScope, bill_id: int) -> Bill:
    bill = (
        Bill.objects.for_scope(scope)
        .select_for_update(of=("self",), no_key=True)
        .select_related("society__organization", "fund")
        .filter(pk=bill_id)
        .first()
    )
    if bill is None:
        raise Http404
    return bill


def rows_of(queryset: QuerySet, columns: dict) -> list:
    return money_rows(list(queryset.values(*columns)), columns)


def bill_rows(rows: list, values: str = "") -> list:
    """Adds the total, what is still due and whether it is overdue to rows of `BILL_COLUMNS`."""
    societies = Society.objects.select_related("organization").in_bulk({row["society_id"] for row in rows})
    dates = {pk: today(society) for pk, society in societies.items()}
    result = []
    for row in rows:
        total = row["charges_total"] + row["penalty_total"] + row["adjustment_total"]
        due = 0 if row["status"] == Bill.Status.CANCELLED else total - row["paid_total"]
        data = money_rows([row], BILL_COLUMNS)[0]
        data.update(
            total=f"{total:.2f}",
            amountDue=f"{due:.2f}",
            isOverdue=due > 0 and row["due_date"] < dates[row["society_id"]],
        )
        result.append(data)
    wanted = [value.strip() for value in values.split(",") if value.strip()]
    if wanted:
        unknown = [value for value in wanted if result and value not in result[0]]
        if unknown:
            raise ValidationError({"values": f"Unknown columns: {', '.join(unknown)}"})
        result = [{key: row[key] for key in wanted} for row in result]
    return result


def bill_detail(bill: Bill) -> dict:
    data = bill_rows(list(Bill.objects.filter(pk=bill.pk).values(*BILL_COLUMNS)))[0]
    lines = {
        "category_id": "categoryId", "description": "description", "basis": "basis",
        "rate": "rate", "quantity": "quantity", "amount": "amount",
    }
    data["lines"] = rows_of(bill.lines.order_by("pk"), lines)
    data["penalties"] = rows_of(BillPenalty.objects.filter(bill=bill).order_by("sequence"), PENALTY_COLUMNS)
    data["adjustments"] = rows_of(BillAdjustment.objects.filter(bill=bill).order_by("pk"), ADJUSTMENT_COLUMNS)
    data["payments"] = rows_of(BillPayment.objects.filter(bill=bill).order_by("pk"), PAYMENT_COLUMNS)
    return data
