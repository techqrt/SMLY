"""The society's own jobs. An order moves no money: its expenses do, when they are approved."""
from django.conf import settings
from django.db import models
from django.db.models import Q

from smly_apps.common.tenancy import SocietyScopedModel


def _user(**kwargs) -> models.ForeignKey:
    return models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", **kwargs)


def _optional(to: str) -> models.ForeignKey:
    return models.ForeignKey(to, on_delete=models.PROTECT, null=True, blank=True, related_name="+")


def _money(**kwargs) -> models.DecimalField:
    return models.DecimalField(max_digits=14, decimal_places=2, **kwargs)


class WorkOrder(SocietyScopedModel):
    class Status(models.TextChoices):
        PENDING_APPROVAL = "pending_approval"
        APPROVED = "approved"
        ASSIGNED = "assigned"
        IN_PROGRESS = "in_progress"
        IN_REVIEW = "in_review"
        COMPLETED = "completed"
        REJECTED = "rejected"
        CANCELLED = "cancelled"

    number = models.PositiveIntegerField()
    complaint = _optional("complaints.Complaint")
    title = models.CharField(max_length=150)
    description = models.CharField(max_length=2000)
    place = models.CharField(max_length=150, blank=True, default="")
    budget = _money()
    approved_budget = _money(null=True, blank=True)
    """The most that has been let through, by approval or by being within the limit."""
    status = models.CharField(max_length=20, choices=Status.choices)
    assigned_staff = _optional("staff.Staff")
    assigned_provider = _optional("service_providers.ServiceProvider")
    start_date = models.DateField(null=True, blank=True)
    due_date = models.DateField(null=True, blank=True)
    created_by = _user()
    approved_by = _user(null=True, blank=True)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    idempotency_key = models.CharField(max_length=80, blank=True, default="")
    request_hash = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        db_table = "work_orders"
        constraints = [
            models.UniqueConstraint(fields=["society", "number"], name="work_orders_number_unique"),
            models.UniqueConstraint(
                fields=["society", "created_by", "idempotency_key"], condition=~Q(idempotency_key=""),
                name="work_orders_key_unique",
            ),
            models.CheckConstraint(condition=Q(budget__gt=0), name="work_orders_budget"),
        ]


class WorkOrderEvent(SocietyScopedModel):
    """The history. Added to, never changed."""

    work_order = models.ForeignKey(WorkOrder, on_delete=models.PROTECT, related_name="+")
    action = models.CharField(max_length=24)
    note = models.CharField(max_length=600, blank=True, default="")
    by = _user()

    class Meta:
        db_table = "work_order_events"


class WorkOrderExpense(SocietyScopedModel):
    work_order = models.ForeignKey(WorkOrder, on_delete=models.PROTECT, related_name="+")
    expense = models.OneToOneField("finance.Expense", on_delete=models.PROTECT, related_name="+")
    idempotency_key = models.CharField(max_length=80, blank=True, default="")
    request_hash = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        db_table = "work_order_expenses"
        constraints = [
            models.UniqueConstraint(
                fields=["work_order", "idempotency_key"], condition=~Q(idempotency_key=""),
                name="work_order_expenses_key_unique",
            ),
        ]
