"""A society's Razorpay keys. Secrets go in and never come out."""
import datetime as dt
import secrets

from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly_apps.audit.writer import record_audit
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.payments.crypto import encrypt
from smly_apps.payments.dataclasses.request import AccountRequest
from smly_apps.payments.models import GatewayAccount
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
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            account = GatewayAccount.objects.filter(society=society).first()
            if account is None:
                missing = [name for name in ("key_secret", "webhook_secret") if not getattr(params, name)]
                if missing:
                    raise ValidationError({name: "This field is required." for name in missing})
                account = GatewayAccount(society=society, webhook_ref=secrets.token_urlsafe(24))
            elif params.webhook_secret:
                # Razorpay retries older events for a day, signed with the old secret.
                account.previous_webhook_secret = account.webhook_secret
                account.previous_secret_until = timezone.now() + dt.timedelta(hours=25)
            old = {"key_id": account.key_id, "is_active": account.is_active} if account.pk else None
            account.key_id, account.is_active = params.key_id, params.is_active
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

    @staticmethod
    def _data(account: GatewayAccount) -> dict:
        return {
            "societyId": account.society_id,
            "keyId": account.key_id,
            "hasKeySecret": bool(account.key_secret),
            "hasWebhookSecret": bool(account.webhook_secret),
            "webhookPath": webhook_path(account),
            "isActive": account.is_active,
        }
