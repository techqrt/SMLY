"""Work held by someone who leaves goes back to the admin. Call inside a transaction."""
from smly_apps.work_orders.models import WorkOrder
from smly_apps.work_orders.views.common import record

Status = WorkOrder.Status
UNFINISHED = (
    Status.PENDING_APPROVAL, Status.APPROVED, Status.ASSIGNED, Status.IN_PROGRESS, Status.IN_REVIEW,
    Status.REJECTED,
)


def release(actor, **assignee) -> int:
    held = WorkOrder.objects.filter(status__in=UNFINISHED, **assignee)
    rows = list(held.select_for_update(of=("self",), no_key=True).select_related("society"))
    for row in rows:
        if row.status in (Status.ASSIGNED, Status.IN_PROGRESS):
            row.status = Status.APPROVED
        row.assigned_staff = row.assigned_provider = None
        if row.status != Status.IN_REVIEW:
            row.started_at = None
        row.save()
        record(row, "unassigned", actor)
    return len(rows)
