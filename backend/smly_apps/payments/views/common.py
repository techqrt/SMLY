from django.db.models import QuerySet
from django.http import Http404

from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.views.common import money_rows

MY_COLUMNS = {
    "id": "transactionId",
    "society_id": "societyId",
    "bill_id": "billId",
    "bill__number": "billNumber",
    "amount": "amount",
    "order_id": "orderId",
    "payment_id": "paymentId",
    "status": "status",
    "unapplied_amount": "unappliedAmount",
    "created_at": "createdAt",
}
TRANSACTION_COLUMNS = {
    **MY_COLUMNS,
    "bill__flat_id": "flatId",
    "payer__name": "payerName",
    "issue": "issue",
    "settlement_id": "settlementId",
    "settlement_utr": "settlementUtr",
    "fee": "fee",
    "tax": "tax",
}
REFUND_COLUMNS = {
    "id": "refundId",
    "society_id": "societyId",
    "transaction_id": "transactionId",
    "amount": "amount",
    "reason": "reason",
    "status": "status",
    "refund_id": "razorpayRefundId",
    "requested_by__name": "requestedBy",
    "created_at": "createdAt",
}


def one(queryset: QuerySet, columns: dict) -> dict:
    return money_rows(list(queryset.values(*columns)), columns)[0]


def find(model, scope: TenantScope, pk: int):
    row = model.objects.for_scope(scope).filter(pk=pk).first()
    if row is None:
        raise Http404
    return row
