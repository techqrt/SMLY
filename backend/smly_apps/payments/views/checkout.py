"""What a resident does: start a payment, confirm it, and see their own."""
import datetime as dt
import secrets

from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.common.exceptions import Conflict
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.views.common import money_rows
from smly_apps.maintenance.access import resident_bills
from smly_apps.maintenance.billing import apply_late_fees
from smly_apps.maintenance.models import Bill
from smly_apps.maintenance.views.common import lock_bill
from smly_apps.organizations.dates import today
from smly_apps.organizations.settings_registry import currency_of
from smly_apps.payments.crypto import decrypt
from smly_apps.payments.dataclasses.request import InitiateRequest, VerifyRequest
from smly_apps.payments.errors import GatewayRejected, GatewayUnavailable, NotConfigured
from smly_apps.payments.gateway import gateway_for, signature_matches
from smly_apps.payments.models import GatewayAccount, GatewayTransaction
from smly_apps.payments.service import paise, settle
from smly_apps.payments.views.common import MY_COLUMNS

Status = GatewayTransaction.Status


class CheckoutView:
    data_get = "Data fetched successfully"
    data_order = "Order created"
    data_paid = "Payment confirmed"
    data_pending = "The payment will be confirmed shortly"

    def initiate_extract(self, params: InitiateRequest, scope: TenantScope, user) -> Response:
        bill = resident_bills(scope, user).select_related("society__organization").filter(pk=params.bill_id).first()
        if bill is None:
            raise Http404
        account = GatewayAccount.objects.filter(society_id=bill.society_id, is_active=True).first()
        if account is None:
            raise NotConfigured
        if currency_of(bill.society) != "INR":
            raise Conflict(Constants.currency_not_supported)
        gateway = gateway_for(account)
        with transaction.atomic():
            # The resident's scope was checked above; this lock is by the bill's own society.
            bill = lock_bill(scope, bill.pk)
            if bill.status == Bill.Status.CANCELLED:
                raise Conflict(Constants.bill_cancelled)
            if not bill.fund.is_active:
                raise Conflict(Constants.fund_inactive)
            apply_late_fees(bill, today(bill.society), user)
            due = bill.due
            if due == 0:
                raise Conflict(Constants.nothing_due)
            if due < 1:
                raise Conflict(Constants.due_too_small)
            row = (
                GatewayTransaction.objects.filter(
                    bill=bill, payer=user, account=account, amount=due, payment_id="",
                    status__in=(Status.CREATED, Status.FAILED),
                    created_at__gte=max(timezone.now() - dt.timedelta(days=1), account.updated_at),
                )
                .exclude(order_id="")
                .first()
            )
            new = row is None
            if new:
                row = GatewayTransaction.objects.create(
                    society=bill.society, account=account, bill=bill, payer=user, amount=due
                )
        if new:
            try:
                order = gateway.create_order(
                    paise(due), f"smly-{row.pk}-{secrets.token_hex(4)}", {"bill_id": str(bill.pk)}
                )
            except (GatewayRejected, GatewayUnavailable):
                row.status, row.issue = Status.FAILED, "No order was created"
                row.save(update_fields=["status", "issue", "updated_at"])
                raise
            row.order_id = order["id"]
            row.save(update_fields=["order_id", "updated_at"])
        data = {
            "transactionId": row.pk,
            "orderId": row.order_id,
            "keyId": account.key_id,
            "amount": f"{due:.2f}",
            "amountPaise": paise(due),
            "currency": "INR",
        }
        return success_response(self.data_order, data, status.HTTP_201_CREATED if new else status.HTTP_200_OK)

    def verify_extract(self, params: VerifyRequest, scope: TenantScope, user) -> Response:
        row = (
            GatewayTransaction.objects.for_scope(scope)
            .select_related("account")
            .filter(pk=params.transaction_id, payer=user)
            .exclude(order_id="")
            .first()
        )
        if row is None:
            raise Http404
        # The order id is the one stored here, never one sent back by the browser.
        message = f"{row.order_id}|{params.razorpay_payment_id}".encode()
        if not signature_matches(decrypt(row.account.key_secret), message, params.razorpay_signature):
            raise ValidationError({"razorpay_signature": Constants.payment_signature_invalid})
        try:
            payment = gateway_for(row.account).fetch_payment(params.razorpay_payment_id)
        except (GatewayRejected, GatewayUnavailable):
            # The webhook or the scheduled check will record it.
            return success_response(self.data_pending, {"transactionId": row.pk, "status": row.status})
        row = settle(row.pk, payment)
        done = row.status in (Status.PAID, Status.UNAPPLIED)
        return success_response(
            self.data_paid if done else self.data_pending, {"transactionId": row.pk, "status": row.status}
        )

    def my_extract(self, params: GetAll, scope: TenantScope, user) -> Response:
        queryset = apply_list_params(
            GatewayTransaction.objects.for_scope(scope).filter(payer=user).order_by("-pk"), params
        )
        rows, meta = paginate(queryset.values(*MY_COLUMNS), params)
        return success_response(self.data_get, {"data": money_rows(rows, MY_COLUMNS, params.values), **meta})
