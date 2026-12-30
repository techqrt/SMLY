from django.conf import settings
from django.db import models

from smly_apps.common.tenancy import SocietyScopedModel


def _user() -> models.ForeignKey:
    return models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")


def file_path(row: "MeetingFile", filename: str) -> str:
    return f"meetings/{row.society_id}/{filename}"


class Meeting(SocietyScopedModel):
    title = models.CharField(max_length=150)
    agenda = models.TextField(max_length=5000)
    place = models.CharField(max_length=150)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(null=True, blank=True)
    all_residents = models.BooleanField(default=False)  # who was asked; the rows say who
    created_by = _user()
    cancelled_at = models.DateTimeField(null=True, blank=True)
    reminded_at = models.DateTimeField(null=True, blank=True)
    minutes = models.TextField(max_length=20000, blank=True, default="")
    minutes_published_at = models.DateTimeField(null=True, blank=True)
    amendments = models.JSONField(default=list, blank=True)
    """[{"note": ..., "at": ...}], added after the minutes are published."""

    class Meta:
        db_table = "meetings"
        indexes = [models.Index(fields=["society", "-starts_at"], name="meetings_time")]


class MeetingInvitee(SocietyScopedModel):
    meeting = models.ForeignKey(Meeting, on_delete=models.PROTECT, related_name="invitees")
    resident = models.ForeignKey("residents.Resident", on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = "meeting_invitees"
        constraints = [models.UniqueConstraint(fields=["meeting", "resident"], name="meeting_invitees_once")]


class MeetingFile(SocietyScopedModel):
    meeting = models.ForeignKey(Meeting, on_delete=models.PROTECT, related_name="files")
    file = models.FileField(upload_to=file_path, max_length=200)
    name = models.CharField(max_length=150)
    content_type = models.CharField(max_length=50)
    size = models.PositiveIntegerField()
    uploaded_by = _user()
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "meeting_files"
