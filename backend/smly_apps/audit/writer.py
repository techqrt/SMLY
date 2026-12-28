from django.db import models

from smly_apps.audit.models import AuditLog
from smly_apps.common.middleware import request_context

REDACTED = "[redacted]"
SENSITIVE_KEYS = ("password", "token", "otp", "secret", "api_key", "authorization", "signature")


def redact(value: object) -> object:
    if isinstance(value, dict):
        return {
            key: REDACTED if any(word in str(key).lower() for word in SENSITIVE_KEYS) else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [redact(item) for item in value]
    return value


def record_audit(
    action: str,
    entity: models.Model,
    actor=None,
    organization_id: int | None = None,
    society_id: int | None = None,
    old_values: dict | None = None,
    new_values: dict | None = None,
) -> AuditLog:
    """Call inside the caller's transaction so the entry rolls back with the change."""
    context = request_context.get()
    return AuditLog.objects.create(
        action=action,
        entity_type=entity._meta.label_lower,
        entity_id=str(entity.pk),
        actor=actor,
        organization_id=organization_id,
        society_id=society_id,
        old_values=redact(old_values),
        new_values=redact(new_values),
        ip_address=context.ip_address,
        user_agent=context.user_agent,
        request_id="" if context.request_id == "-" else context.request_id,
    )
