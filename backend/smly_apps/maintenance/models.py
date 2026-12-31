"""Charges, plans and bills. Bills do not touch the ledger; only money received does."""
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower

from smly_apps.common.tenancy import SocietyScopedModel
from smly_apps.finance.models import money


class ChargeCategory(SocietyScopedModel):
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=300, blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "charge_categories"
        constraints = [models.UniqueConstraint("society", Lower("name"), name="charge_categories_name_unique")]


class LateFee(models.Model):
    """Held by a plan and copied onto each bill, so a change affects later bills only."""

    class Type(models.TextChoices):
        NONE = "none"
        FIXED = "fixed"
        PERCENT = "percent"

    class Repeat(models.TextChoices):
        ONCE = "once"
        MONTHLY = "monthly"

    late_fee_type = models.CharField(max_length=10, choices=Type.choices, default=Type.NONE)
    late_fee_value = money(default=0)
    late_fee_repeat = models.CharField(max_length=10, choices=Repeat.choices, default=Repeat.ONCE)
    grace_days = models.PositiveSmallIntegerField(default=0)

    class Meta:
        abstract = True


class MaintenancePlan(SocietyScopedModel, LateFee):
    class AppliesTo(models.TextChoices):
        ALL = "all"
        FLAT_TYPES = "flat_types"
        FLATS = "flats"

    name = models.CharField(max_length=100)
    fund = models.ForeignKey("finance.Fund", on_delete=models.PROTECT, related_name="+")
    issue_day = models.PositiveSmallIntegerField(default=1)
    due_days = models.PositiveSmallIntegerField(default=15)
    applies_to = models.CharField(max_length=10, choices=AppliesTo.choices, default=AppliesTo.ALL)
    flat_types = models.JSONField(default=list, blank=True)
    flats = models.ManyToManyField("units.Flat", blank=True, related_name="+")
    auto_generate = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "maintenance_plans"
        constraints = [models.UniqueConstraint("society", Lower("name"), name="maintenance_plans_name_unique")]


class PlanCharge(SocietyScopedModel):
    class Basis(models.TextChoices):
        PER_FLAT = "per_flat"
        PER_SQFT = "per_sqft"

    plan = models.ForeignKey(MaintenancePlan, on_delete=models.CASCADE, related_name="charges")
    category = models.ForeignKey(ChargeCategory, on_delete=models.PROTECT, related_name="+")
    basis = models.CharField(max_length=10, choices=Basis.choices)
    rate = money()

    class Meta:
        db_table = "plan_charges"
        constraints = [
            models.UniqueConstraint(fields=["plan", "category"], name="plan_charges_one_per_category"),
            models.CheckConstraint(condition=Q(rate__gt=0), name="plan_charges_rate_positive"),
        ]


class Bill(SocietyScopedModel, LateFee):
    class Status(models.TextChoices):
        UNPAID = "unpaid"
        PART_PAID = "part_paid"
        PAID = "paid"
        CANCELLED = "cancelled"

    number = models.PositiveIntegerField()
    flat = models.ForeignKey("units.Flat", on_delete=models.PROTECT, related_name="+")
    plan = models.ForeignKey(MaintenancePlan, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    fund = models.ForeignKey("finance.Fund", on_delete=models.PROTECT, related_name="+")
    period = models.DateField()
    """The first day of the month billed for."""
    issue_date = models.DateField()
    due_date = models.DateField()
    charges_total = money(default=0)
    penalty_total = money(default=0)
    adjustment_total = money(default=0)
    paid_total = money(default=0)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.UNPAID)
    notes = models.CharField(max_length=300, blank=True, default="")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    """Empty for bills made by the scheduled job."""
    idempotency_key = models.CharField(max_length=80, blank=True, default="")
    """Set on one-off bills made through the API, so a repeated submit makes one."""
    request_hash = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        db_table = "bills"
        constraints = [
            models.UniqueConstraint(fields=["society", "number"], name="bills_number_unique"),
            models.UniqueConstraint(
                fields=["society", "idempotency_key"], condition=~Q(idempotency_key=""), name="bills_key_unique"
            ),
            models.UniqueConstraint(
                fields=["flat", "plan", "period"],
                condition=Q(plan__isnull=False) & ~Q(status="cancelled"),
                name="bills_one_live_per_flat_plan_month",
            ),
            models.CheckConstraint(condition=Q(paid_total__gte=0), name="bills_paid_not_negative"),
            models.CheckConstraint(
                condition=Q(paid_total__lte=F("charges_total") + F("penalty_total") + F("adjustment_total")),
                name="bills_due_not_negative",
            ),
        ]
        indexes = [models.Index(fields=["society", "period"], name="bills_society_period")]

    @property
    def total(self) -> Decimal:
        return self.charges_total + self.penalty_total + self.adjustment_total

    @property
    def due(self) -> Decimal:
        return self.total - self.paid_total

    def refresh_status(self) -> None:
        if self.status == self.Status.CANCELLED:
            return
        if self.due == 0:
            self.status = self.Status.PAID
        else:
            self.status = self.Status.PART_PAID if self.paid_total > 0 else self.Status.UNPAID


class BillLine(SocietyScopedModel):
    bill = models.ForeignKey(Bill, on_delete=models.PROTECT, related_name="lines")
    category = models.ForeignKey(ChargeCategory, on_delete=models.PROTECT, related_name="+")
    description = models.CharField(max_length=300, blank=True, default="")
    basis = models.CharField(max_length=10, choices=PlanCharge.Basis.choices)
    rate = money()
    quantity = models.DecimalField(max_digits=10, decimal_places=2)
    amount = money()

    class Meta:
        db_table = "bill_lines"


class BillPenalty(SocietyScopedModel):
    bill = models.ForeignKey(Bill, on_delete=models.PROTECT, related_name="penalties")
    sequence = models.PositiveSmallIntegerField()
    amount = money()
    applied_on = models.DateField()
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "bill_penalties"
        constraints = [models.UniqueConstraint(fields=["bill", "sequence"], name="bill_penalties_once")]


class BillAdjustment(SocietyScopedModel):
    class Kind(models.TextChoices):
        CHARGE = "charge"
        DISCOUNT = "discount"
        CORRECTION = "correction"
        LATE_FEE_WAIVER = "late_fee_waiver"

    bill = models.ForeignKey(Bill, on_delete=models.PROTECT, related_name="adjustments")
    amount = money()
    """Plus adds to the bill, minus waives."""
    kind = models.CharField(max_length=20, choices=Kind.choices)
    reason = models.CharField(max_length=300)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = "bill_adjustments"
        constraints = [models.CheckConstraint(condition=~Q(amount=0), name="bill_adjustments_not_zero")]


class BillPayment(SocietyScopedModel):
    class Method(models.TextChoices):
        CASH = "cash"
        CHEQUE = "cheque"
        BANK_TRANSFER = "bank_transfer"
        UPI = "upi"
        OTHER = "other"
        ONLINE = "online"

    bill = models.ForeignKey(Bill, on_delete=models.PROTECT, related_name="payments")
    amount = money()
    paid_on = models.DateField()
    method = models.CharField(max_length=20, choices=Method.choices)
    reference = models.CharField(max_length=100, blank=True, default="")
    ledger_entry = models.ForeignKey("finance.LedgerEntry", on_delete=models.PROTECT, related_name="+")
    received_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    """Empty for online payments: nobody on the society's side took the money."""
    refunded_amount = money(default=0)
    reversed_at = models.DateTimeField(null=True, blank=True)
    reversal_reason = models.CharField(max_length=300, blank=True, default="")
    idempotency_key = models.CharField(max_length=80)
    request_hash = models.CharField(max_length=64)

    class Meta:
        db_table = "bill_payments"
        constraints = [
            models.UniqueConstraint(fields=["society", "idempotency_key"], name="bill_payments_key_unique"),
            models.CheckConstraint(condition=Q(amount__gt=0), name="bill_payments_amount_positive"),
            models.CheckConstraint(
                condition=Q(refunded_amount__gte=0, refunded_amount__lte=F("amount")),
                name="bill_payments_refund_within_amount",
            ),
        ]
