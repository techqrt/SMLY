from django.conf import settings
from django.db import models

from smly_apps.common.models import TimeStampedModel
from smly_apps.common.tenancy import SocietyScopedModel


class Device(TimeStampedModel):
    """A phone that may be pushed to, for as long as the sign-in that registered it lasts."""

    class Platform(models.TextChoices):
        ANDROID = "android"
        IOS = "ios"
        WEB = "web"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    session = models.ForeignKey("accounts.UserSession", on_delete=models.CASCADE, related_name="+")
    token = models.CharField(max_length=300, unique=True)
    platform = models.CharField(max_length=10, choices=Platform.choices)

    class Meta:
        db_table = "devices"


class Category(models.TextChoices):
    GATE = "gate"
    BILLING = "billing"
    WORK = "work"
    BOOKINGS = "bookings"
    SOCIETY = "society"


class Channel(models.TextChoices):
    PUSH = "push"
    EMAIL = "email"


class Notification(SocietyScopedModel):
    """One person's inbox entry."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    category = models.CharField(max_length=10, choices=Category.choices)
    event = models.CharField(max_length=40)
    title = models.CharField(max_length=150)
    body = models.CharField(max_length=300)
    data = models.JSONField(default=dict)
    read_at = models.DateTimeField(null=True, blank=True)
    hidden_at = models.DateTimeField(null=True, blank=True)
    dedupe_key = models.CharField(max_length=60, null=True, blank=True)
    """Set where the same message must not be made twice."""

    class Meta:
        db_table = "notifications"
        constraints = [models.UniqueConstraint(fields=["user", "dedupe_key"], name="notifications_dedupe")]
        indexes = [models.Index(fields=["user", "-created_at"], name="notifications_inbox")]


class NotificationDelivery(TimeStampedModel):
    class Status(models.TextChoices):
        QUEUED = "queued"
        SENDING = "sending"
        SENT = "sent"
        FAILED = "failed"
        SKIPPED = "skipped"

    notification = models.ForeignKey(Notification, on_delete=models.CASCADE, related_name="+")
    channel = models.CharField(max_length=10, choices=Channel.choices)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.QUEUED)
    attempts = models.PositiveSmallIntegerField(default=0)
    reason = models.CharField(max_length=100, blank=True, default="")
    sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "notification_deliveries"
        constraints = [
            models.UniqueConstraint(fields=["notification", "channel"], name="deliveries_once"),
        ]
        indexes = [models.Index(fields=["status"], name="deliveries_status")]


class NotificationPreference(TimeStampedModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    category = models.CharField(max_length=10, choices=Category.choices)
    channel = models.CharField(max_length=10, choices=Channel.choices)
    enabled = models.BooleanField()

    class Meta:
        db_table = "notification_preferences"
        constraints = [
            models.UniqueConstraint(fields=["user", "category", "channel"], name="preferences_once"),
        ]


class ChannelAccount(SocietyScopedModel):
    """The society's own sender. The secret is stored encrypted and never read back."""

    channel = models.CharField(max_length=10, choices=Channel.choices)
    sender = models.EmailField()
    host = models.CharField(max_length=200)
    port = models.PositiveIntegerField()
    username = models.CharField(max_length=200)
    secret = models.TextField()
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "channel_accounts"
        constraints = [models.UniqueConstraint(fields=["society", "channel"], name="channel_accounts_once")]
