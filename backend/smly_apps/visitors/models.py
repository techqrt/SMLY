from django.conf import settings
from django.db import models
from django.db.models import F, Q

from smly_apps.common.tenancy import SocietyScopedModel


def _user(**kwargs) -> models.ForeignKey:
    return models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", **kwargs)


def photo_path(row: "Visit", filename: str) -> str:
    return f"visitors/{row.society_id}/{filename}"


def document_path(row: "VisitDocument", filename: str) -> str:
    return f"visitor-ids/{row.society_id}/{filename}"


class VisitInvitation(SocietyScopedModel):
    """A resident's advance yes. Only a keyed hash of its code is kept."""

    flat = models.ForeignKey("units.Flat", on_delete=models.PROTECT, related_name="+")
    created_by = _user()
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, blank=True, default="")
    valid_from = models.DateTimeField()
    valid_until = models.DateTimeField()
    single_use = models.BooleanField(default=True)
    code_hash = models.CharField(max_length=64)
    revoked_at = models.DateTimeField(null=True, blank=True)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "invitations_to_visit"
        constraints = [
            models.UniqueConstraint(fields=["society", "code_hash"], name="visit_codes_unique"),
            models.CheckConstraint(condition=Q(valid_until__gt=F("valid_from")), name="visit_invitation_order"),
        ]


class Visit(SocietyScopedModel):
    class Status(models.TextChoices):
        PENDING = "pending"
        APPROVED = "approved"
        REJECTED = "rejected"
        CHECKED_IN = "checked_in"
        CHECKED_OUT = "checked_out"
        CANCELLED = "cancelled"

    flat = models.ForeignKey("units.Flat", on_delete=models.PROTECT, related_name="+")
    gate = models.ForeignKey("security.Gate", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, blank=True, default="")
    purpose = models.CharField(max_length=200, blank=True, default="")
    people = models.PositiveSmallIntegerField(default=1)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    invitation = models.ForeignKey(
        VisitInvitation, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    registered_by = _user()
    decided_by = _user(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    checked_in_at = models.DateTimeField(null=True, blank=True)
    checked_out_at = models.DateTimeField(null=True, blank=True)
    photo = models.FileField(upload_to=photo_path, max_length=200, blank=True)
    photo_hidden_at = models.DateTimeField(null=True, blank=True)
    photo_hidden_by = _user(null=True, blank=True)
    photo_hidden_reason = models.CharField(max_length=300, blank=True, default="")
    closed_automatically = models.BooleanField(default=False)
    idempotency_key = models.CharField(max_length=80, blank=True, default="")
    request_hash = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        db_table = "visits"
        constraints = [
            models.UniqueConstraint(
                fields=["society", "registered_by", "idempotency_key"], condition=~Q(idempotency_key=""),
                name="visits_key_unique",
            )
        ]
        indexes = [
            models.Index(fields=["society", "status"], name="visits_society_status"),
            models.Index(fields=["flat", "created_at"], name="visits_flat_created"),
        ]


class VisitDocument(SocietyScopedModel):
    visit = models.ForeignKey(Visit, on_delete=models.PROTECT, related_name="documents")
    file = models.FileField(upload_to=document_path, max_length=200)
    content_type = models.CharField(max_length=40)
    size = models.PositiveIntegerField()
    uploaded_by = _user()
    hidden_at = models.DateTimeField(null=True, blank=True)
    hidden_by = _user(null=True, blank=True)
    hidden_reason = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        db_table = "visit_documents"
