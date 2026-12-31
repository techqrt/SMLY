from django.db.models import Model

from smly.constants import Constants
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict


def apply_changes(instance: Model, changes: dict, actor, action: str, **audit_scope) -> None:
    """Saves only what differs and audits the old and new values. Call inside a transaction."""
    old = {field: getattr(instance, field) for field, value in changes.items() if getattr(instance, field) != value}
    if not old:
        return
    for field in old:
        setattr(instance, field, changes[field])
    instance.save(update_fields=[*old, "updated_at"])
    new = {field: changes[field] for field in old}
    record_audit(action=action, entity=instance, actor=actor, old_values=old, new_values=new, **audit_scope)


def check_version(instance: Model, changes: dict) -> None:
    """Call with the row locked. Removes `updated_at` from the changes."""
    seen = changes.pop("updated_at", None)
    if seen is not None and seen != instance.updated_at:
        raise Conflict(Constants.changed_elsewhere)
