from django.db.models import Model

from smly_apps.audit.writer import record_audit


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
