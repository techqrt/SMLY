"""Funds and their ledger. A balance changes only through `finance.ledger`."""
from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower

from smly_apps.common.tenancy import SocietyScopedModel


def money(**kwargs) -> models.DecimalField:
    return models.DecimalField(max_digits=14, decimal_places=2, **kwargs)


class Fund(SocietyScopedModel):
    class Type(models.TextChoices):
        MAINTENANCE = "maintenance"
        RESERVE = "reserve"
        SPECIAL = "special"
        OTHER = "other"

    name = models.CharField(max_length=100)
    fund_type = models.CharField(max_length=20, choices=Type.choices)
    description = models.CharField(max_length=300, blank=True, default="")
    balance = money(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "funds"
        constraints = [
            models.UniqueConstraint("society", Lower("name"), name="funds_name_unique"),
            models.CheckConstraint(condition=Q(balance__gte=0), name="funds_balance_not_negative"),
        ]


class FundTransfer(SocietyScopedModel):
    from_fund = models.ForeignKey(Fund, on_delete=models.PROTECT, related_name="+")
    to_fund = models.ForeignKey(Fund, on_delete=models.PROTECT, related_name="+")
    amount = money()
    transfer_date = models.DateField()
    reason = models.CharField(max_length=300)
    idempotency_key = models.CharField(max_length=80)
    request_hash = models.CharField(max_length=64)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = "fund_transfers"
        constraints = [
            models.UniqueConstraint(fields=["society", "idempotency_key"], name="fund_transfers_key_unique"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="fund_transfers_amount_positive"),
            models.CheckConstraint(condition=~Q(from_fund=F("to_fund")), name="fund_transfers_two_funds"),
        ]


class LedgerEntry(SocietyScopedModel):
    """Append only: a database trigger refuses updates and deletes."""

    class Type(models.TextChoices):
        OPENING = "opening"
        TRANSFER = "transfer"
        REVERSAL = "reversal"
        BILL_PAYMENT = "bill_payment"
        REFUND = "refund"

    fund = models.ForeignKey(Fund, on_delete=models.PROTECT, related_name="entries")
    amount = money()
    """Positive is money in, negative is money out."""
    balance_after = money()
    entry_type = models.CharField(max_length=20, choices=Type.choices)
    entry_date = models.DateField()
    description = models.CharField(max_length=300, blank=True, default="")
    transfer = models.ForeignKey(
        FundTransfer, on_delete=models.PROTECT, null=True, blank=True, related_name="entries"
    )
    reverses = models.OneToOneField(
        "self", on_delete=models.PROTECT, null=True, blank=True, related_name="reversed_by"
    )
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = "ledger_entries"
        constraints = [models.CheckConstraint(condition=~Q(amount=0), name="ledger_entries_amount_not_zero")]
        indexes = [models.Index(fields=["fund", "entry_date"], name="ledger_fund_date")]
