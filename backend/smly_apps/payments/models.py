"""Online payments through each society's own Razorpay account. No card or bank details are kept."""
from django.conf import settings
from django.db import models
from django.db.models import Q

from smly_apps.common.tenancy import SocietyScopedModel
from smly_apps.finance.models import money


class GatewayAccount(SocietyScopedModel):
    key_id = models.CharField(max_length=60)
    key_secret = models.TextField()
    webhook_secret = models.TextField()
    previous_webhook_secret = models.TextField(blank=True, default="")
    previous_secret_until = models.DateTimeField(null=True, blank=True)
    webhook_ref = models.CharField(max_length=60, unique=True)
    """Names the society in the webhook address, so its secret is found without trusting the body."""
    is_active = models.BooleanField(default=True)
    last_webhook_at = models.DateTimeField(null=True, blank=True)
    last_rejected_webhook_at = models.DateTimeField(null=True, blank=True)
    """A wrong webhook secret shows only here."""

    class Meta:
        db_table = "gateway_accounts"
        constraints = [models.UniqueConstraint(fields=["society"], name="gateway_accounts_one_per_society")]


class GatewayTransaction(SocietyScopedModel):
    class Status(models.TextChoices):
        CREATED = "created"
        PAID = "paid"
        FAILED = "failed"
        UNAPPLIED = "unapplied"

    account = models.ForeignKey(GatewayAccount, on_delete=models.PROTECT, related_name="+")
    bill = models.ForeignKey("maintenance.Bill", on_delete=models.PROTECT, related_name="+")
    payer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    amount = money()
    order_id = models.CharField(max_length=60, blank=True, default="")
    payment_id = models.CharField(max_length=60, blank=True, default="")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.CREATED)
    bill_payment = models.OneToOneField(
        "maintenance.BillPayment", on_delete=models.PROTECT, null=True, blank=True, related_name="transaction"
    )
    unapplied_amount = money(default=0)
    """Held at Razorpay, counted neither on the bill nor in a fund, waiting to be refunded."""
    issue = models.CharField(max_length=200, blank=True, default="")
    settlement_id = models.CharField(max_length=60, blank=True, default="")
    settlement_utr = models.CharField(max_length=80, blank=True, default="")
    fee = money(null=True, blank=True)
    tax = money(null=True, blank=True)

    class Meta:
        db_table = "gateway_transactions"
        constraints = [
            models.UniqueConstraint(
                fields=["payment_id"], condition=~Q(payment_id=""), name="gateway_transactions_payment_once"
            ),
            models.CheckConstraint(condition=Q(unapplied_amount__gte=0), name="gateway_unapplied_not_negative"),
        ]
        indexes = [models.Index(fields=["account", "order_id"], name="gateway_order")]


class Refund(SocietyScopedModel):
    class Status(models.TextChoices):
        PENDING = "pending"
        PROCESSED = "processed"
        FAILED = "failed"

    transaction = models.ForeignKey(GatewayTransaction, on_delete=models.PROTECT, related_name="refunds")
    amount = money()
    reason = models.CharField(max_length=300)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    refund_id = models.CharField(max_length=60, blank=True, default="")
    from_unapplied = models.BooleanField(default=False)
    ledger_entry = models.ForeignKey(
        "finance.LedgerEntry", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    idempotency_key = models.CharField(max_length=80)
    request_hash = models.CharField(max_length=64)

    class Meta:
        db_table = "refunds"
        constraints = [
            models.UniqueConstraint(fields=["society", "idempotency_key"], name="refunds_key_unique"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="refunds_amount_positive"),
        ]


class WebhookEvent(SocietyScopedModel):
    account = models.ForeignKey(GatewayAccount, on_delete=models.PROTECT, related_name="+")
    event_id = models.CharField(max_length=100)
    event_type = models.CharField(max_length=60)

    class Meta:
        db_table = "webhook_events"
        constraints = [models.UniqueConstraint(fields=["account", "event_id"], name="webhook_events_once")]
