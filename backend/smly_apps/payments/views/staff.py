"""What the society's staff do: see transactions, refund and reconcile."""
import hashlib
import json

from django.db import transaction
from django.http import Http404, HttpResponse
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.access.permission_registry import Perm
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.ledger import post
from smly_apps.finance.models import Fund, LedgerEntry
from smly_apps.finance.views.common import money_rows
from smly_apps.maintenance.billing import apply_late_fees
from smly_apps.maintenance.pdf import receipt_pdf
from smly_apps.maintenance.views.bill import pdf_response
from smly_apps.maintenance.views.common import lock_bill
from smly_apps.organizations.dates import today
from smly_apps.payments.dataclasses.request import ReconcileRunRequest, RefundRequest
from smly_apps.payments.errors import NotConfigured
from smly_apps.payments.gateway import gateway_for
from smly_apps.payments.models import GatewayAccount, GatewayTransaction, Refund
from smly_apps.payments.service import (
    open_since,
    recheck,
    reconcile_settlements,
    refundable,
    send_refund,
)
from smly_apps.payments.views.common import REFUND_COLUMNS, TRANSACTION_COLUMNS, find, one


class TransactionView:
    data_get = "Data fetched successfully"
    data_checked = "Checked with Razorpay"

    def get_all_extract(self, params: GetAll, scope: TenantScope) -> Response:
        queryset = apply_list_params(
            GatewayTransaction.objects.for_scope(scope).order_by("-pk"), params,
            search_fields=("order_id", "payment_id"),
        )
        rows, meta = paginate(queryset.values(*TRANSACTION_COLUMNS), params)
        data = money_rows(rows, TRANSACTION_COLUMNS, params.values)
        return success_response(self.data_get, {"data": data, **meta})

    def get_extract(self, scope: TenantScope, transaction_id: int) -> Response:
        row = find(GatewayTransaction, scope, transaction_id)
        return success_response(self.data_get, self._data(row.pk))

    def receipt_extract(self, scope: TenantScope, user, transaction_id: int) -> HttpResponse:
        row = (
            GatewayTransaction.objects.select_related(
                "bill_payment__bill__society__organization", "bill_payment__bill__flat__building"
            )
            .filter(pk=transaction_id, society_id__in=scope.society_ids)
            .first()
        )
        viewers = scope.restrict_to_permissions((Perm.payment_view,)).society_ids
        if row is None or row.bill_payment is None or (row.payer_id != user.pk and row.society_id not in viewers):
            raise Http404
        return pdf_response(receipt_pdf(row.bill_payment), f"receipt-{row.bill_payment_id}")

    def reconcile_extract(self, scope: TenantScope, transaction_id: int) -> Response:
        row = recheck(find(GatewayTransaction, scope, transaction_id))
        return success_response(self.data_checked, self._data(row.pk))

    def run_extract(self, params: ReconcileRunRequest, scope: TenantScope) -> Response:
        if params.society_id not in scope.society_ids:
            raise Http404
        account = GatewayAccount.objects.filter(society_id=params.society_id).first()
        if account is None:
            raise NotConfigured
        rows = list(open_since(days=35).filter(account=account).select_related("account"))
        for row in rows:
            recheck(row)
        pending = Refund.objects.filter(society_id=params.society_id, status=Refund.Status.PENDING)
        for refund_id in list(pending.values_list("pk", flat=True)):
            send_refund(refund_id)
        result = reconcile_settlements(account, params.year, params.month)
        return success_response(self.data_checked, {"rechecked": len(rows), **result})

    @staticmethod
    def _data(pk: int) -> dict:
        return one(GatewayTransaction.objects.filter(pk=pk), TRANSACTION_COLUMNS)


class RefundView:
    data_get = "Data fetched successfully"
    data_create = "Refund requested"
    data_refused = "Razorpay refused the refund; nothing was taken"

    def get_all_extract(self, params: GetAll, scope: TenantScope) -> Response:
        queryset = apply_list_params(Refund.objects.for_scope(scope).order_by("-pk"), params)
        rows, meta = paginate(queryset.values(*REFUND_COLUMNS), params)
        return success_response(self.data_get, {"data": money_rows(rows, REFUND_COLUMNS, params.values), **meta})

    def get_extract(self, scope: TenantScope, refund_id: int) -> Response:
        refund = find(Refund, scope, refund_id)
        return success_response(self.data_get, one(Refund.objects.filter(pk=refund.pk), REFUND_COLUMNS))

    def create_extract(self, params: RefundRequest, key: str, scope: TenantScope, actor) -> Response:
        if not key or len(key) > 80:
            raise ValidationError({"Idempotency-Key": "Send this header, at most 80 characters"})
        found = find(GatewayTransaction, scope, params.transaction_id)
        # Fails here, before any money is moved, if the keys cannot be read.
        gateway_for(found.account)
        sent = [params.transaction_id, str(params.amount), params.reason]
        digest = hashlib.sha256(json.dumps(sent).encode()).hexdigest()
        with transaction.atomic():
            bill = lock_bill(scope, found.bill_id)
            row = GatewayTransaction.objects.select_for_update(no_key=True).get(pk=found.pk)
            refund = Refund.objects.filter(society_id=row.society_id, idempotency_key=key).first()
            if refund:
                if refund.request_hash != digest:
                    raise Conflict(Constants.refund_key_reused)
            else:
                refund = self._reserve(bill, row, params, actor, key, digest)
        refund = send_refund(refund.pk)
        message = self.data_refused if refund.status == Refund.Status.FAILED else self.data_create
        return success_response(
            message, one(Refund.objects.filter(pk=refund.pk), REFUND_COLUMNS), status.HTTP_201_CREATED
        )

    @staticmethod
    def _reserve(bill, row: GatewayTransaction, params: RefundRequest, actor, key: str, digest: str) -> Refund:
        """Takes the money out before Razorpay is asked, so it cannot be spent twice."""
        available = refundable(row)
        if available <= 0:
            raise Conflict(Constants.nothing_to_refund)
        amount = params.amount or available
        if amount > available:
            raise Conflict(Constants.over_refund)
        if amount < 1:
            raise ValidationError({"amount": "At least INR 1.00"})
        refund = Refund(
            society=row.society, transaction=row, amount=amount, reason=params.reason,
            from_unapplied=row.unapplied_amount > 0, requested_by=actor,
            idempotency_key=key, request_hash=digest,
        )
        if refund.from_unapplied:
            row.unapplied_amount -= amount
            row.save(update_fields=["unapplied_amount", "updated_at"])
            refund.save()
        else:
            fund = Fund.objects.select_for_update(no_key=True).select_related("society").get(pk=bill.fund_id)
            refund.ledger_entry = post(
                fund, -amount, LedgerEntry.Type.REFUND, today(bill.society), actor,
                f"Refund, bill {bill.number}",
            )
            refund.save()
            payment = row.bill_payment
            payment.refunded_amount += amount
            payment.save(update_fields=["refunded_amount", "updated_at"])
            bill.paid_total -= amount
            apply_late_fees(bill, today(bill.society), actor)
        record_audit(
            action="refund_requested", entity=refund, actor=actor,
            new_values={"transaction_id": row.pk, "amount": amount, "reason": params.reason},
            organization_id=refund.organization_id, society_id=refund.society_id,
        )
        return refund
