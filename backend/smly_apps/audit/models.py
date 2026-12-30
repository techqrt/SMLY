from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import models


class AppendOnlyError(Exception):
    pass


class AuditLogQuerySet(models.QuerySet):
    def update(self, **kwargs) -> int:
        raise AppendOnlyError("Audit entries cannot be changed")

    def delete(self) -> tuple:
        raise AppendOnlyError("Audit entries cannot be deleted")


class AuditLog(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, related_name="+")
    organization = models.ForeignKey(
        "organizations.Organization", on_delete=models.PROTECT, null=True, related_name="+"
    )
    society = models.ForeignKey("organizations.Society", on_delete=models.PROTECT, null=True, related_name="+")
    action = models.CharField(max_length=50)
    entity_type = models.CharField(max_length=100)
    entity_id = models.CharField(max_length=50)
    old_values = models.JSONField(null=True, encoder=DjangoJSONEncoder)
    new_values = models.JSONField(null=True, encoder=DjangoJSONEncoder)
    ip_address = models.GenericIPAddressField(null=True)
    user_agent = models.CharField(max_length=500, blank=True, default="")
    request_id = models.CharField(max_length=32, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    objects = AuditLogQuerySet.as_manager()

    class Meta:
        db_table = "audit_logs"
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(fields=["society", "created_at"], name="audit_society_time"),
            models.Index(fields=["entity_type", "entity_id"], name="audit_entity"),
            models.Index(fields=["organization", "created_at"], name="audit_organization_time"),
            models.Index(fields=["actor", "created_at"], name="audit_actor_time"),
            models.Index(fields=["action", "created_at"], name="audit_action_time"),
        ]

    def save(self, *args, **kwargs) -> None:
        if not self._state.adding:
            raise AppendOnlyError("Audit entries cannot be changed")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs) -> tuple:
        raise AppendOnlyError("Audit entries cannot be deleted")
