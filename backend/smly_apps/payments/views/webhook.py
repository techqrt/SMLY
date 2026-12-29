"""Razorpay's notifications. Nothing is read from a body whose signature does not match."""
import hashlib
import json

from django.db import IntegrityError, transaction
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.common.responses import success_response
from smly_apps.payments.crypto import decrypt
from smly_apps.payments.gateway import signature_matches
from smly_apps.payments.models import GatewayAccount, GatewayTransaction, Refund, WebhookEvent
from smly_apps.payments.service import finish_refund, settle

PAYMENT_EVENTS = ("payment.captured", "payment.failed", "order.paid")
REFUND_EVENTS = {"refund.processed": "processed", "refund.failed": "failed"}


def _entity(payload: dict, name: str) -> dict:
    found = payload.get(name)
    entity = found.get("entity") if isinstance(found, dict) else None
    return entity if isinstance(entity, dict) else {}


def _note(account: GatewayAccount, row: GatewayTransaction, text: str) -> None:
    row.issue = text[:200]
    row.save(update_fields=["issue", "updated_at"])


def _payment_event(account: GatewayAccount, payload: dict) -> None:
    payment = _entity(payload, "payment")
    order_id = payment.get("order_id")
    if not order_id:
        return
    row = GatewayTransaction.objects.filter(account=account, order_id=order_id).order_by("pk").first()
    if row:
        settle(row.pk, payment)


def _refund_event(account: GatewayAccount, payload: dict, outcome: str) -> None:
    entity = _entity(payload, "refund")
    refund_id, payment_id = entity.get("id"), entity.get("payment_id")
    if not refund_id or not payment_id:
        return
    ours = Refund.objects.filter(transaction__account=account, transaction__payment_id=payment_id)
    found = ours.filter(refund_id=refund_id).first()
    notes = entity.get("notes")
    number = str(notes.get("smly_refund", "")) if isinstance(notes, dict) else ""
    if found is None and number.isascii() and number.isdigit():
        # Our request reached Razorpay but its answer was lost.
        found = ours.filter(pk=int(number), refund_id="").first()
    if found:
        finish_refund(found.pk, outcome, refund_id)
        return
    row = GatewayTransaction.objects.filter(account=account, payment_id=payment_id).first()
    if row and outcome == "processed":
        _note(account, row, f"Refunded outside SMLY: {refund_id}")


def _dispute_event(account: GatewayAccount, payload: dict, name: str) -> None:
    payment_id = _entity(payload, "dispute").get("payment_id")
    row = payment_id and GatewayTransaction.objects.filter(account=account, payment_id=payment_id).first()
    if row:
        _note(account, row, f"Dispute {name.rsplit('.', 1)[-1]}")


class WebhookView:
    data_done = "Received"

    def receive_extract(self, request: Request, webhook_ref: str) -> Response:
        account = GatewayAccount.objects.filter(webhook_ref=webhook_ref).first()
        if account is None:
            raise Http404
        body = request.body
        given = request.headers.get("X-Razorpay-Signature", "")
        secrets = [account.webhook_secret]
        if account.previous_secret_until and account.previous_secret_until > timezone.now():
            secrets.append(account.previous_webhook_secret)
        if not any(signature_matches(decrypt(secret), body, given) for secret in secrets):
            raise ValidationError({"signature": Constants.payment_signature_invalid})
        try:
            event = json.loads(body)
            name, payload = str(event["event"]), dict(event.get("payload") or {})
        except (ValueError, KeyError, TypeError) as error:
            raise ValidationError({"body": "Not a Razorpay event"}) from error
        event_id = request.headers.get("x-razorpay-event-id") or hashlib.sha256(body).hexdigest()
        # The record of the event and what it did are saved together, or neither is.
        with transaction.atomic():
            try:
                with transaction.atomic():
                    WebhookEvent.objects.create(
                        society=account.society, account=account,
                        event_id=event_id[:100], event_type=name[:60],
                    )
            except IntegrityError:
                return success_response(self.data_done)
            if name in PAYMENT_EVENTS:
                _payment_event(account, payload)
            elif name in REFUND_EVENTS:
                _refund_event(account, payload, REFUND_EVENTS[name])
            elif name.startswith("payment.dispute."):
                _dispute_event(account, payload, name)
        return success_response(self.data_done)
