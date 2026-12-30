from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from smly_apps.common.tenancy import SocietyScopedModel


def _user(**kwargs) -> models.ForeignKey:
    return models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", **kwargs)


def _optional(to: str) -> models.ForeignKey:
    return models.ForeignKey(to, on_delete=models.PROTECT, null=True, blank=True, related_name="+")


def complaint_path(row: "ComplaintFile", filename: str) -> str:
    return f"complaints/{row.society_id}/{filename}"


class ComplaintCategory(SocietyScopedModel):
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "complaint_categories"
        constraints = [models.UniqueConstraint("society", Lower("name"), name="complaint_categories_name_unique")]


class Complaint(SocietyScopedModel):
    """No flat means a common area. Assigned to at most one admin, staff member or provider."""

    class Status(models.TextChoices):
        PENDING = "pending"
        ASSIGNED = "assigned"
        IN_PROGRESS = "in_progress"
        IN_REVIEW = "in_review"
        COMPLETED = "completed"
        REJECTED = "rejected"
        CANCELLED = "cancelled"

    class Priority(models.TextChoices):
        LOW = "low"
        NORMAL = "normal"
        HIGH = "high"
        URGENT = "urgent"

    number = models.PositiveIntegerField()
    flat = _optional("units.Flat")
    category = models.ForeignKey(ComplaintCategory, on_delete=models.PROTECT, related_name="+")
    title = models.CharField(max_length=150)
    description = models.CharField(max_length=2000)
    place = models.CharField(max_length=150, blank=True, default="")
    priority = models.CharField(max_length=10, choices=Priority.choices, default=Priority.NORMAL)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    raised_by = _user()
    assigned_user = _user(null=True, blank=True)
    assigned_staff = _optional("staff.Staff")
    assigned_provider = _optional("service_providers.ServiceProvider")
    completed_at = models.DateTimeField(null=True, blank=True)
    rating = models.PositiveSmallIntegerField(null=True, blank=True)
    feedback = models.CharField(max_length=500, blank=True, default="")
    is_hidden = models.BooleanField(default=False)
    """Its text is kept from the neighbours."""
    idempotency_key = models.CharField(max_length=80, blank=True, default="")
    request_hash = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        db_table = "complaints"
        constraints = [
            models.UniqueConstraint(fields=["society", "number"], name="complaints_number_unique"),
            models.UniqueConstraint(
                fields=["society", "raised_by", "idempotency_key"], condition=~Q(idempotency_key=""),
                name="complaints_key_unique",
            ),
            models.CheckConstraint(
                condition=Q(rating__isnull=True) | Q(rating__gte=1, rating__lte=5), name="complaints_rating"
            ),
        ]
        indexes = [models.Index(fields=["flat", "created_at"], name="complaints_flat_created")]


class ComplaintFile(SocietyScopedModel):
    complaint = models.ForeignKey(Complaint, on_delete=models.PROTECT, related_name="+")
    file = models.FileField(upload_to=complaint_path, max_length=200)
    content_type = models.CharField(max_length=40)
    size = models.PositiveIntegerField()
    uploaded_by = _user()
    digest = models.CharField(max_length=64, blank=True, default="")
    removed_at = models.DateTimeField(null=True, blank=True)
    removed_by = _user(null=True, blank=True)

    class Meta:
        db_table = "complaint_files"


class ComplaintEvent(SocietyScopedModel):
    """The history. Added to, never changed."""

    complaint = models.ForeignKey(Complaint, on_delete=models.PROTECT, related_name="+")
    action = models.CharField(max_length=20)
    note = models.CharField(max_length=600, blank=True, default="")
    by = _user()

    class Meta:
        db_table = "complaint_events"
