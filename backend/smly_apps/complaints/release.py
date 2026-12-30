"""Work held by someone who leaves goes back to the admin. Call inside a transaction."""
from smly_apps.access.holders import holders_of
from smly_apps.access.permission_registry import Perm
from smly_apps.audit.writer import record_audit
from smly_apps.complaints.models import Complaint, ComplaintEvent

Status = Complaint.Status


def release(actor, **assignee) -> int:
    """One already in review stays there, with nobody: sending it back returns it to the admin."""
    held = Complaint.objects.filter(status__in=(Status.ASSIGNED, Status.IN_PROGRESS, Status.IN_REVIEW), **assignee)
    rows = list(held.select_for_update(no_key=True).select_related("society"))
    for row in rows:
        if row.status != Status.IN_REVIEW:
            row.status = Status.PENDING
        row.assigned_staff = row.assigned_provider = row.assigned_user = None
        row.save()
        ComplaintEvent.objects.create(society=row.society, complaint=row, action="unassigned", by=actor)
        record_audit(
            action="complaint_unassigned", entity=row, actor=actor, new_values={"status": row.status},
            organization_id=row.organization_id, society_id=row.society_id,
        )
    return len(rows)


def release_admin(actor, user_id: int, society_id: int) -> int:
    """After an admin is removed, unless they can still manage complaints there."""
    if user_id in holders_of(society_id, Perm.complaint_manage):
        return 0
    return release(actor, assigned_user_id=user_id, society_id=society_id)
