from django.conf import settings
from django.db import models

from smly_apps.common.models import TimeStampedModel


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
