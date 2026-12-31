"""One room per society, so a message belongs to its society and nothing else."""
from django.conf import settings
from django.db import models
from django.db.models import Q

from smly_apps.common.tenancy import SocietyScopedModel


def _user(**kwargs) -> models.ForeignKey:
    return models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", **kwargs)


def photo_path(row: "ChatMessage", filename: str) -> str:
    return f"chat/{row.society_id}/{filename}"


class ChatMessage(SocietyScopedModel):
    sender = _user()
    sender_label = models.CharField(max_length=200)  # name and flat as they were when sent
    text = models.CharField(max_length=2000, blank=True, default="")
    photo = models.FileField(upload_to=photo_path, max_length=200, blank=True)
    removed_at = models.DateTimeField(null=True, blank=True)
    removed_by = _user(null=True, blank=True)
    client_key = models.CharField(max_length=80, blank=True, default="")  # the app's Idempotency-Key

    class Meta:
        db_table = "chat_messages"
        indexes = [
            models.Index(fields=["society", "-id"], name="chat_messages_page"),
            models.Index(fields=["sender", "created_at"], name="chat_messages_sender"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["society", "sender", "client_key"], condition=~Q(client_key=""),
                name="chat_messages_key_once",
            )
        ]


class ChatReport(SocietyScopedModel):
    message = models.ForeignKey(ChatMessage, on_delete=models.PROTECT, related_name="+")
    reporter = _user()
    reason = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        db_table = "chat_reports"
        constraints = [models.UniqueConstraint(fields=["message", "reporter"], name="chat_reports_once")]


class ChatMute(SocietyScopedModel):
    user = _user()
    muted_by = _user()
    ended_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "chat_mutes"
        constraints = [
            models.UniqueConstraint(
                fields=["society", "user"], condition=Q(ended_at__isnull=True), name="chat_mutes_once"
            )
        ]


class ChatMember(SocietyScopedModel):
    """What the room keeps about a person. Who may enter is decided by `access`, not by this row."""

    user = _user()
    last_read_id = models.BigIntegerField(default=0)
    push = models.BooleanField(default=True)

    class Meta:
        db_table = "chat_members"
        constraints = [models.UniqueConstraint(fields=["society", "user"], name="chat_members_once")]
