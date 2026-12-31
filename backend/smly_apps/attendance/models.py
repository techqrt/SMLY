from django.conf import settings
from django.db import models
from django.db.models import Q

from smly_apps.common.tenancy import SocietyScopedModel


def _user(**kwargs) -> models.ForeignKey:
    return models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", **kwargs)


def photo_path(row: "DomesticWorker", filename: str) -> str:
    return f"domestic-workers/{row.society_id}/{filename}"


class StaffAttendance(SocietyScopedModel):
    """One stay of a staff member. Guards are not here: their shifts record it."""

    staff = models.ForeignKey("staff.Staff", on_delete=models.PROTECT, related_name="+")
    day = models.DateField()  # in the society's timezone, the day they came in
    in_at = models.DateTimeField()
    out_at = models.DateTimeField(null=True, blank=True)
    marked_in_by = _user()
    marked_out_by = _user(null=True, blank=True)
    cancelled_at = models.DateTimeField(null=True, blank=True)  # marked by mistake
    cancelled_by = _user(null=True, blank=True)

    class Meta:
        db_table = "staff_attendance"
        indexes = [models.Index(fields=["society", "day"], name="attendance_society_day")]
        constraints = [
            models.UniqueConstraint(
                fields=["staff"], condition=Q(out_at__isnull=True, cancelled_at__isnull=True),
                name="attendance_open_once",
            )
        ]


class DomesticWorker(SocietyScopedModel):
    """One profile per phone in a society, shared by every flat that employs the person."""

    class Kind(models.TextChoices):
        MAID = "maid"
        COOK = "cook"
        DRIVER = "driver"
        NANNY = "nanny"
        GARDENER = "gardener"
        CLEANER = "cleaner"
        OTHER = "other"

    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    photo = models.FileField(upload_to=photo_path, max_length=200, blank=True)
    blocked_at = models.DateTimeField(null=True, blank=True)  # for the whole society

    class Meta:
        db_table = "domestic_workers"
        constraints = [models.UniqueConstraint(fields=["society", "phone"], name="domestic_workers_phone")]


class WorkerFlat(SocietyScopedModel):
    worker = models.ForeignKey(DomesticWorker, on_delete=models.PROTECT, related_name="links")
    flat = models.ForeignKey("units.Flat", on_delete=models.PROTECT, related_name="+")
    added_by = _user()
    blocked_at = models.DateTimeField(null=True, blank=True)  # for this flat only
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "worker_flats"
        constraints = [
            models.UniqueConstraint(
                fields=["worker", "flat"], condition=Q(ended_at__isnull=True), name="worker_flats_once"
            )
        ]


class WorkerEntry(SocietyScopedModel):
    worker = models.ForeignKey(DomesticWorker, on_delete=models.PROTECT, related_name="+")
    in_at = models.DateTimeField()
    out_at = models.DateTimeField(null=True, blank=True)
    checked_in_by = _user()
    checked_out_by = _user(null=True, blank=True)

    class Meta:
        db_table = "worker_entries"
        indexes = [models.Index(fields=["worker", "in_at"], name="worker_entries_time")]
        constraints = [
            models.UniqueConstraint(fields=["worker"], condition=Q(out_at__isnull=True), name="worker_inside_once")
        ]
