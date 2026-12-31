import uuid

from django.conf import settings
from django.db import models
from django.db.models import QuerySet
from django.utils import timezone


class UserSession(models.Model):
    """One signed in device. Only the newest refresh token of a session is accepted."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="sessions")
    refresh_jti = models.CharField(max_length=64, blank=True, default="")
    device_name = models.CharField(max_length=100, blank=True, default="")
    user_agent = models.CharField(max_length=500, blank=True, default="")
    ip_address = models.GenericIPAddressField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "user_sessions"
        indexes = [models.Index(fields=["user", "revoked_at"], name="sessions_user_active")]

    @staticmethod
    def active_for(user) -> QuerySet:
        return UserSession.objects.filter(user=user, revoked_at__isnull=True, expires_at__gt=timezone.now())

    @staticmethod
    def revoke(queryset: QuerySet) -> int:
        """Ends the sign-ins, and push to their phones with them."""
        # Imported here: the notification models point at this one.
        from smly_apps.notifications.models import Device

        ids = list(queryset.filter(revoked_at__isnull=True).values_list("pk", flat=True))
        Device.objects.filter(session_id__in=ids).delete()
        return UserSession.objects.filter(pk__in=ids, revoked_at__isnull=True).update(revoked_at=timezone.now())
