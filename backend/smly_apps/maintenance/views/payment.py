"""Money received against a bill. It goes into the plan's fund through the ledger."""
import datetime as dt
import hashlib
import json

from django.db import transaction
from django.http import Http404, HttpResponse
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.ledger import lock_funds, post, require_held
from smly_apps.finance.models import LedgerEntry
from smly_apps.finance.views.common import money_rows
from smly_apps.maintenance.notices import payment_received, payment_reversed
from smly_apps.maintenance.billing import apply_late_fees
from smly_apps.maintenance.dataclasses.request import PaymentRequest, ReversePaymentRequest
from smly_apps.maintenance.models import Bill, BillPayment
from smly_apps.maintenance.pdf import receipt_pdf
from smly_apps.maintenance.views.bill import pdf_response, viewable_or_own
from smly_apps.maintenance.views.common import PAYMENT_COLUMNS, find, lock_bill, rows_of
from smly_apps.organizations.dates import past_date, today


class PaymentView:
    data_get = "Data fetched successfully"
    data_create = "Payment recorded"
    data_repeat = "This payment was already recorded"
    data_reverse = "Payment reversed"

    def get_all_extract(self, params: GetAll, scope: TenantScope) -> Response:
        queryset = apply_list_params(
            BillPayment.objects.for_scope(scope).order_by("-pk"), params,
            search_fields=("reference",), date_field="paid_on",
        )
        rows, meta = paginate(queryset.values(*PAYMENT_COLUMNS), params)
        return success_response(self.data_get, {"data": money_rows(rows, PAYMENT_COLUMNS, params.values), **meta})

    def get_extract(self, scope: TenantScope, payment_id: int) -> Response:
        return success_response(self.data_get, self._data(find(BillPayment, scope, payment_id)))

    def create_extract(
        self, params: PaymentRequest, key: str, scope: TenantScope, actor, bill_id: int
    ) -> Response:
        if not key or len(key) > 80:
            raise ValidationError({"Idempotency-Key": "Send this header, at most 80 characters"})
        sent = [bill_id, f"{params.amount:.2f}", str(params.paid_on), params.method, params.reference]
        digest = hashlib.sha256(json.dumps(sent).encode()).hexdigest()
        with transaction.atomic():
            bill = lock_bill(scope, bill_id)
            earlier = BillPayment.objects.filter(society_id=bill.society_id, idempotency_key=key).first()
            if earlier:
                if earlier.request_hash != digest:
                    raise Conflict(Constants.payment_key_reused)
                if earlier.reversed_at:
                    raise Conflict(Constants.payment_key_reversed)
                return success_response(self.data_repeat, self._data(earlier))
            if bill.status == Bill.Status.CANCELLED:
                raise Conflict(Constants.bill_cancelled)
            on = past_date(bill.society, params.paid_on, "paid_on")
            if on < min(bill.period, bill.issue_date) - dt.timedelta(days=31):
                raise ValidationError({"paid_on": "This is more than a month before the bill"})
            if on == today(bill.society):
                # A fee the daily job has not added yet is already owed, and can be paid now.
                apply_late_fees(bill, on, actor)
            if params.amount > bill.due:
                raise Conflict(Constants.over_payment)
            same = BillPayment.objects.filter(
                bill=bill, amount=params.amount, paid_on=on, method=params.method,
                reference=params.reference, reversed_at__isnull=True,
            )
            if not params.confirm and same.exists():
                raise Conflict(Constants.payment_duplicate)
            fund = lock_funds(scope, [bill.fund_id])[bill.fund_id]
            entry = post(
                fund, params.amount, LedgerEntry.Type.BILL_PAYMENT, on, actor, f"Bill {bill.number}"
            )
            payment = BillPayment.objects.create(
                society=bill.society, bill=bill, amount=params.amount, paid_on=on, method=params.method,
                reference=params.reference, ledger_entry=entry, received_by=actor,
                idempotency_key=key, request_hash=digest,
            )
            bill.paid_total += params.amount
            self._audit("bill_payment_recorded", payment, actor, {"bill_id": bill.pk, "amount": params.amount})
            # A late entry of an earlier payment can take away fees that should not have applied.
            apply_late_fees(bill, today(bill.society), actor)
            payment_received(bill, params.amount)
        return success_response(self.data_create, self._data(payment), status.HTTP_201_CREATED)

    def reverse_extract(
        self, params: ReversePaymentRequest, scope: TenantScope, actor, payment_id: int
    ) -> Response:
        """For a wrong or bounced payment. The fund must still hold the money."""
        with transaction.atomic():
            bill = lock_bill(scope, find(BillPayment, scope, payment_id).bill_id)
            # Read after the lock: a parallel reversal has committed by now.
            payment = BillPayment.objects.select_related("ledger_entry").filter(pk=payment_id, bill=bill).first()
            if payment is None:
                raise Http404
            if payment.method == BillPayment.Method.ONLINE:
                raise Conflict(Constants.refund_instead)
            if payment.reversed_at:
                raise Conflict(Constants.payment_reversed)
            on = past_date(bill.society, params.entry_date, "entry_date")
            if on < payment.paid_on:
                raise ValidationError({"entry_date": "A reversal cannot be dated before the payment"})
            fund = lock_funds(scope, [payment.ledger_entry.fund_id])[payment.ledger_entry.fund_id]
            require_held(fund, payment.amount, on)
            post(
                fund, -payment.amount, LedgerEntry.Type.REVERSAL, on, actor, params.reason,
                reverses=payment.ledger_entry,
            )
            payment.reversed_at = timezone.now()
            payment.reversal_reason = params.reason
            payment.save(update_fields=["reversed_at", "reversal_reason", "updated_at"])
            bill.paid_total -= payment.amount
            self._audit("bill_payment_reversed", payment, actor, {"reason": params.reason})
            apply_late_fees(bill, today(bill.society), actor)
            payment_reversed(bill, payment.amount)
        return success_response(self.data_reverse, self._data(payment), status.HTTP_201_CREATED)

    def receipt_extract(self, scope: TenantScope, user, permission: str, payment_id: int) -> HttpResponse:
        payment = (
            BillPayment.objects.select_related("bill__society__organization", "bill__flat__building")
            .filter(pk=payment_id, society_id__in=scope.society_ids)
            .first()
        )
        if payment is None:
            raise Http404
        viewable_or_own(scope, user, permission, payment.bill_id)
        return pdf_response(receipt_pdf(payment), f"receipt-{payment.pk}")

    @staticmethod
    def _data(payment: BillPayment) -> dict:
        return rows_of(BillPayment.objects.filter(pk=payment.pk), PAYMENT_COLUMNS)[0]

    @staticmethod
    def _audit(action: str, payment: BillPayment, actor, values: dict) -> None:
        record_audit(
            action=action, entity=payment, actor=actor, new_values=values,
            organization_id=payment.organization_id, society_id=payment.society_id,
        )
