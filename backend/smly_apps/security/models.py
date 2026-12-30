from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower

from smly_apps.common.tenancy import SocietyScopedModel


def _user(**kwargs) -> models.ForeignKey:
    return models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", **kwargs)


def checkin_path(row: "GuardShift", filename: str) -> str:
    return f"checkins/{row.society_id}/{filename}"


def incident_path(row: "IncidentPhoto", filename: str) -> str:
    return f"incidents/{row.society_id}/{filename}"


class Gate(SocietyScopedModel):
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=300, blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "gates"
        constraints = [models.UniqueConstraint("society", Lower("name"), name="gates_name_unique")]


class GuardShift(SocietyScopedModel):
    """One duty. Attendance is the two times on it."""

    staff = models.ForeignKey("staff.Staff", on_delete=models.PROTECT, related_name="+")
    gate = models.ForeignKey(Gate, on_delete=models.PROTECT, related_name="+")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    checked_in_at = models.DateTimeField(null=True, blank=True)
    check_in_photo = models.FileField(upload_to=checkin_path, max_length=200, blank=True)
    checked_out_at = models.DateTimeField(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)
    correction_reason = models.CharField(max_length=300, blank=True, default="")
    created_by = _user()

    class Meta:
        db_table = "guard_shifts"
        constraints = [models.CheckConstraint(condition=Q(ends_at__gt=F("starts_at")), name="guard_shifts_order")]
        indexes = [
            models.Index(fields=["society", "starts_at"], name="guard_shifts_society_start"),
            models.Index(fields=["staff", "starts_at"], name="guard_shifts_staff_start"),
        ]


class Incident(SocietyScopedModel):
    class Kind(models.TextChoices):
        SUSPICIOUS = "suspicious"
        ACCIDENT = "accident"
        SECURITY = "security"
        OTHER = "other"

    class Status(models.TextChoices):
        OPEN = "open"
        RESOLVED = "resolved"

    number = models.PositiveIntegerField()
    kind = models.CharField(max_length=12, choices=Kind.choices)
    title = models.CharField(max_length=150)
    description = models.CharField(max_length=2000)
    place = models.CharField(max_length=150, blank=True, default="")
    gate = models.ForeignKey(Gate, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    occurred_at = models.DateTimeField()
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    reported_by = _user()
    resolution = models.CharField(max_length=1000, blank=True, default="")
    resolved_by = _user(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    idempotency_key = models.CharField(max_length=80, blank=True, default="")
    request_hash = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        db_table = "incidents"
        constraints = [
            models.UniqueConstraint(fields=["society", "number"], name="incidents_number_unique"),
            models.UniqueConstraint(
                fields=["society", "reported_by", "idempotency_key"], condition=~Q(idempotency_key=""),
                name="incidents_key_unique",
            ),
        ]


class IncidentPhoto(SocietyScopedModel):
    incident = models.ForeignKey(Incident, on_delete=models.PROTECT, related_name="photos")
    file = models.FileField(upload_to=incident_path, max_length=200)
    name = models.CharField(max_length=150)
    content_type = models.CharField(max_length=40)
    size = models.PositiveIntegerField()
    uploaded_by = _user()
    hidden_at = models.DateTimeField(null=True, blank=True)
    """A hidden photo is kept but no longer shown to anyone."""
    hidden_by = _user(null=True, blank=True)
    hidden_reason = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        db_table = "incident_photos"


class HandoverReport(SocietyScopedModel):
    shift = models.OneToOneField(GuardShift, on_delete=models.PROTECT, related_name="handover")
    notes = models.CharField(max_length=2000)
    open_incidents = models.JSONField(default=list)
    """The incidents open when it was written."""
    pending_visits = models.JSONField(default=list)
    created_by = _user()
    acknowledged_by = _user(null=True, blank=True)
    acknowledged_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "handover_reports"
