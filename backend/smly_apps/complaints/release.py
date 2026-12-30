"""Work held by someone who leaves goes back to the admin. Call inside a transaction."""
from smly_apps.audit.writer import record_audit
from smly_apps.complaints.models import Complaint, ComplaintEvent

Status = Complaint.Status


def release(actor, **assignee) -> int:
    held = Complaint.objects.filter(status__in=(Status.ASSIGNED, Status.IN_PROGRESS), **assignee)
    rows = list(held.select_for_update(no_key=True).select_related("society"))
    for row in rows:
        row.status = Status.PENDING
        row.assigned_staff = row.assigned_provider = row.assigned_user = None
        row.save()
        ComplaintEvent.objects.create(society=row.society, complaint=row, action="unassigned", by=actor)
        record_audit(
            action="complaint_unassigned", entity=row, actor=actor, new_values={"status": row.status},
            organization_id=row.organization_id, society_id=row.society_id,
        )
    return len(rows)
