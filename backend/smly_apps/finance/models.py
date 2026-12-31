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
        INCOME = "income"
        EXPENSE = "expense"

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
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    """Empty when the system posted it, such as a payment gateway fee."""

    class Meta:
        db_table = "ledger_entries"
        constraints = [models.CheckConstraint(condition=~Q(amount=0), name="ledger_entries_amount_not_zero")]
        indexes = [models.Index(fields=["fund", "entry_date"], name="ledger_fund_date")]


def _user(**kwargs) -> models.ForeignKey:
    return models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", **kwargs)


class Method(models.TextChoices):
    CASH = "cash"
    CHEQUE = "cheque"
    BANK_TRANSFER = "bank_transfer"
    UPI = "upi"
    OTHER = "other"


class Income(SocietyScopedModel):
    """Money other than maintenance."""

    number = models.PositiveIntegerField()
    fund = models.ForeignKey(Fund, on_delete=models.PROTECT, related_name="+")
    amount = money()
    received_on = models.DateField()
    source = models.CharField(max_length=150)
    received_from = models.CharField(max_length=150, blank=True, default="")
    method = models.CharField(max_length=20, choices=Method.choices)
    reference = models.CharField(max_length=100, blank=True, default="")
    notes = models.CharField(max_length=300, blank=True, default="")
    ledger_entry = models.ForeignKey(LedgerEntry, on_delete=models.PROTECT, related_name="+")
    cancelled_at = models.DateTimeField(null=True, blank=True)
    cancel_reason = models.CharField(max_length=300, blank=True, default="")
    created_by = _user()
    idempotency_key = models.CharField(max_length=80)
    request_hash = models.CharField(max_length=64)

    class Meta:
        db_table = "incomes"
        constraints = [
            models.UniqueConstraint(fields=["society", "number"], name="incomes_number_unique"),
            models.UniqueConstraint(fields=["society", "idempotency_key"], name="incomes_key_unique"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="incomes_amount_positive"),
        ]


class ExpenseCategory(SocietyScopedModel):
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=300, blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "expense_categories"
        constraints = [models.UniqueConstraint("society", Lower("name"), name="expense_categories_name_unique")]


class Expense(SocietyScopedModel):
    class Status(models.TextChoices):
        DRAFT = "draft"
        SUBMITTED = "submitted"
        APPROVED = "approved"
        REJECTED = "rejected"
        CANCELLED = "cancelled"

    number = models.PositiveIntegerField()
    category = models.ForeignKey(ExpenseCategory, on_delete=models.PROTECT, related_name="+")
    fund = models.ForeignKey(Fund, on_delete=models.PROTECT, related_name="+")
    amount = money()
    expense_date = models.DateField()
    vendor = models.CharField(max_length=150, blank=True, default="")
    description = models.CharField(max_length=500)
    place = models.CharField(max_length=150, blank=True, default="")
    method = models.CharField(max_length=20, choices=Method.choices, default=Method.OTHER)
    reference = models.CharField(max_length=100, blank=True, default="")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    created_by = _user(null=True, blank=True)
    submitted_by = _user(null=True, blank=True)
    decided_by = _user(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    reason = models.CharField(max_length=300, blank=True, default="")
    """Why it was rejected or cancelled."""
    ledger_entry = models.ForeignKey(
        LedgerEntry, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    gateway_transaction = models.OneToOneField(
        "payments.GatewayTransaction", on_delete=models.PROTECT, null=True, blank=True, related_name="fee_expense"
    )
    idempotency_key = models.CharField(max_length=80, blank=True, default="")
    """Set only for expenses entered through the API; other modules raise theirs once."""
    request_hash = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        db_table = "expenses"
        constraints = [
            models.UniqueConstraint(fields=["society", "number"], name="expenses_number_unique"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="expenses_amount_positive"),
            models.UniqueConstraint(
                fields=["society", "idempotency_key"], condition=~Q(idempotency_key=""), name="expenses_key_unique"
            ),
        ]
        indexes = [models.Index(fields=["society", "expense_date"], name="expenses_society_date")]


def attachment_path(row: "ExpenseAttachment", filename: str) -> str:
    return f"expenses/{row.society_id}/{filename}"


class ExpenseAttachment(SocietyScopedModel):
    expense = models.ForeignKey(Expense, on_delete=models.PROTECT, related_name="attachments")
    file = models.FileField(upload_to=attachment_path, max_length=200)
    name = models.CharField(max_length=150)
    content_type = models.CharField(max_length=40)
    size = models.PositiveIntegerField()
    uploaded_by = _user()

    class Meta:
        db_table = "expense_attachments"
