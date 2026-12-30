from smly_apps.audit.writer import record_audit


def audit(action: str, row, actor, values: dict) -> None:
    record_audit(
        action=action, entity=row, actor=actor, new_values=values,
        organization_id=row.organization_id, society_id=row.society_id,
    )
