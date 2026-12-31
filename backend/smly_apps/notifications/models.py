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
    EMERGENCY = "emergency"


class Channel(models.TextChoices):
    PUSH = "push"
    EMAIL = "email"
    SMS = "sms"
    WHATSAPP = "whatsapp"


class Broadcast(SocietyScopedModel):
    """A message an admin or guard sent to residents."""

    class Audience(models.TextChoices):
        SOCIETY = "society"
        WING = "wing"
        FLATS = "flats"

    title = models.CharField(max_length=150)
    body = models.CharField(max_length=300)
    audience = models.CharField(max_length=10, choices=Audience.choices)
    wing = models.ForeignKey("units.Wing", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    flats = models.JSONField(default=list, blank=True)
    urgent = models.BooleanField(default=False)
    sent_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    request_id = models.UUIDField()
    """Chosen by the client, so that sending a request twice sends once."""
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    withdrawn_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    withdraw_reason = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        db_table = "broadcasts"
        constraints = [models.UniqueConstraint(fields=["society", "request_id"], name="broadcasts_once")]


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
    broadcast = models.ForeignKey(Broadcast, on_delete=models.PROTECT, null=True, blank=True, related_name="+")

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


class ChannelAccount(TimeStampedModel):
    """A society's own sender; with no society, RWP's, used for OTPs only.

    `sender` is the address, SMS header or WhatsApp number. The secret (password or API key) is
    stored encrypted and never read back.
    """

    organization = models.ForeignKey("organizations.Organization", on_delete=models.PROTECT, related_name="+")
    society = models.ForeignKey(
        "organizations.Society", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    channel = models.CharField(max_length=10, choices=Channel.choices)
    sender = models.CharField(max_length=200)
    host = models.CharField(max_length=200, blank=True, default="")
    port = models.PositiveIntegerField(null=True, blank=True)
    username = models.CharField(max_length=200, blank=True, default="")
    secret = models.TextField()
    otp_template_id = models.CharField(max_length=100, blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "channel_accounts"
        constraints = [
            models.UniqueConstraint(
                fields=["organization", "society", "channel"], nulls_distinct=False,
                name="channel_accounts_once",
            ),
        ]


class NotificationTemplate(SocietyScopedModel):
    """Wording for one event on one channel. SMS and WhatsApp send nothing without one."""

    event = models.CharField(max_length=40)
    channel = models.CharField(max_length=10, choices=Channel.choices)
    subject = models.CharField(max_length=150, blank=True, default="")
    body = models.CharField(max_length=1000)
    provider_template_id = models.CharField(max_length=100, blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "notification_templates"
        constraints = [
            models.UniqueConstraint(fields=["society", "event", "channel"], name="templates_once"),
        ]
