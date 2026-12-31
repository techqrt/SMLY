"""A society's Razorpay keys. Secrets go in and never come out."""
import datetime as dt
import secrets

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.payments.crypto import decrypt, encrypt
from smly_apps.payments.dataclasses.request import AccountRequest
from smly_apps.payments.errors import GatewayRejected
from smly_apps.payments.gateway import gateway_for
from smly_apps.payments.models import GatewayAccount, GatewayTransaction
from smly_apps.units.views.common import lock_society


def webhook_path(account: GatewayAccount) -> str:
    return f"/api/v1/payments/webhook/razorpay/{account.webhook_ref}/"


class AccountView:
    data_get = "Data fetched successfully"
    data_save = "Payment account saved"

    def get_extract(self, scope: TenantScope, society_id: int) -> Response:
        account = GatewayAccount.objects.for_scope(scope).filter(society_id=society_id).first()
        if account is None:
            raise Http404
        return success_response(self.data_get, self._data(account))

    def save_extract(self, params: AccountRequest, scope: TenantScope, actor) -> Response:
        self._check(params, scope)
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            account = GatewayAccount.objects.filter(society=society).first()
            if account is None:
                missing = [name for name in ("key_secret", "webhook_secret") if not getattr(params, name)]
                if missing:
                    raise ValidationError({name: "This field is required." for name in missing})
                account = GatewayAccount(society=society, webhook_ref=secrets.token_urlsafe(24))
            elif params.webhook_secret and params.webhook_secret != decrypt(account.webhook_secret):
                # Razorpay retries older events for a day, signed with the old secret.
                account.previous_webhook_secret = account.webhook_secret
                account.previous_secret_until = timezone.now() + dt.timedelta(hours=25)
            old = {"key_id": account.key_id, "is_active": account.is_active} if account.pk else None
            account.key_id = params.key_id
            if params.is_active is not None:
                account.is_active = params.is_active
            if params.key_secret:
                account.key_secret = encrypt(params.key_secret)
            if params.webhook_secret:
                account.webhook_secret = encrypt(params.webhook_secret)
            account.save()
            changed = [name for name in ("key_secret", "webhook_secret") if getattr(params, name)]
            record_audit(
                action="gateway_account_saved", entity=account, actor=actor, old_values=old,
                new_values={"key_id": account.key_id, "is_active": account.is_active, "replaced": changed},
                organization_id=account.organization_id, society_id=account.society_id,
            )
        return success_response(self.data_save, self._data(account))

    def _check(self, params: AccountRequest, scope: TenantScope) -> None:
        """Refuses a risky save without `confirm`, and keys Razorpay does not accept."""
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            account = GatewayAccount.objects.filter(society=society).first()
            new_key = account is None or account.key_id != params.key_id
            if not (new_key or params.key_secret):
                return
            secret = encrypt(params.key_secret) if params.key_secret else account and account.key_secret
            if not secret:
                return  # The save asks for the missing secrets.
            risks = self._risks(params, society, account) if new_key and not params.confirm else []
        if risks:
            raise Conflict(". ".join([*risks, Constants.keys_confirm]))
        try:
            # Outside the transaction: Razorpay may be slow.
            gateway_for(GatewayAccount(society=society, key_id=params.key_id, key_secret=secret)).check()
        except GatewayRejected:
            raise ValidationError({"key_secret": Constants.keys_refused}) from None

    @staticmethod
    def _risks(params: AccountRequest, society, account: GatewayAccount | None) -> list:
        risks = []
        if not settings.DEBUG and params.key_id.startswith("rzp_test_"):
            risks.append(Constants.keys_test)
        if GatewayAccount.objects.filter(key_id=params.key_id).exclude(society=society).exists():
            risks.append(Constants.keys_shared)
        Status = GatewayTransaction.Status
        # Money taken, or an order that may still be paid.
        live = Q(status__in=(Status.PAID, Status.UNAPPLIED)) | Q(
            created_at__gte=timezone.now() - dt.timedelta(days=6), order_id__gt=""
        )
        if account and GatewayTransaction.objects.filter(live, account=account).exists():
            risks.append(Constants.keys_changed)
        return risks

    @staticmethod
    def _data(account: GatewayAccount) -> dict:
        return {
            "societyId": account.society_id,
            "keyId": account.key_id,
            "hasKeySecret": bool(account.key_secret),
            "hasWebhookSecret": bool(account.webhook_secret),
            "webhookPath": webhook_path(account),
            "isActive": account.is_active,
            "lastAcceptedAt": account.last_webhook_at,
            "lastRejectedAt": account.last_rejected_webhook_at,
        }
