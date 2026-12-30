from django.db.models import Sum

from smly_apps.access.holders import holders_of
from smly_apps.access.permission_registry import Perm
from smly_apps.audit.writer import record_audit
from smly_apps.common.names import known_as
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.models import Expense
from smly_apps.finance.views.common import money_rows
from smly_apps.notifications.events import COMPLAINTS, publish, society_group
from smly_apps.organizations.dates import today
from smly_apps.organizations.models import Society
from smly_apps.work_orders.access import viewed_societies
from smly_apps.work_orders.models import WorkOrder, WorkOrderEvent, WorkOrderExpense

# What whoever does the work sees: the job, not what the society means to spend.
WORKER_COLUMNS = {
    "id": "workOrderId",
    "society_id": "societyId",
    "number": "number",
    "title": "title",
    "description": "description",
    "place": "place",
    "status": "status",
    "start_date": "startDate",
    "due_date": "dueDate",
    "started_at": "startedAt",
    "completed_at": "completedAt",
    "created_at": "createdAt",
}
COLUMNS = {
    **WORKER_COLUMNS,
    "complaint_id": "complaintId",
    "budget": "budget",
    "approved_budget": "approvedBudget",
    "approved_by__name": "approvedBy",
    "created_by__name": "createdBy",
    "assigned_staff_id": "assignedStaffId",
    "assigned_staff__name": "assignedStaff",
    "assigned_provider_id": "assignedProviderId",
    "assigned_provider__business_name": "assignedProvider",
}


DONE = (WorkOrder.Status.COMPLETED, WorkOrder.Status.REJECTED, WorkOrder.Status.CANCELLED)


def _spent(ids: list) -> dict:
    found = (
        WorkOrderExpense.objects.filter(work_order_id__in=ids, expense__status=Expense.Status.APPROVED)
        .values("work_order_id")
        .annotate(total=Sum("expense__amount"))
    )
    return {r["work_order_id"]: r["total"] for r in found}


def rows(ids: list, scope: TenantScope, values: str = "") -> list:
    viewed = viewed_societies(scope)
    found = {
        r["id"]: r
        for r in WorkOrder.objects.filter(pk__in=ids).values(*COLUMNS, "created_by_id", "approved_by_id")
    }
    spent = _spent(ids)
    people: dict = {}
    for row in found.values():
        people.setdefault(row["society_id"], set()).update((row["created_by_id"], row["approved_by_id"]))
    people = {society: known_as(society, users) for society, users in people.items()}
    zones = {s.pk: today(s) for s in Society.objects.select_related("organization").filter(pk__in=people)}
    result = []
    for pk in ids:
        row = found[pk]
        full = row["society_id"] in viewed
        columns = COLUMNS if full else WORKER_COLUMNS
        known = people[row["society_id"]]
        row["created_by__name"] = known[row["created_by_id"]][0]
        if row["approved_by_id"]:
            row["approved_by__name"] = known[row["approved_by_id"]][0]
        data = money_rows([{name: row[name] for name in columns}], columns, values)[0]
        if full and not values:
            data["spent"] = f"{spent.get(pk, 0):.2f}"
        if not values:
            late = row["due_date"] and row["due_date"] < zones[row["society_id"]]
            data["overdue"] = bool(late and row["status"] not in DONE)
        result.append(data)
    return result


# Orders with work still to come.
RUNNING = (
    WorkOrder.Status.PENDING_APPROVAL, WorkOrder.Status.APPROVED,
    WorkOrder.Status.ASSIGNED, WorkOrder.Status.IN_PROGRESS,
)


def complaint_closed(complaint, actor) -> None:
    """A rejected or cancelled complaint: its running orders are for an admin to stop or keep."""
    running = WorkOrder.objects.filter(complaint_id=complaint.pk, status__in=RUNNING)
    for order in running.select_related("society").order_by("pk"):
        record(order, "complaint_closed", actor, f"Complaint {complaint.number} was closed")
        users = holders_of(order.society_id, Perm.work_manage)
        tell("work_order_complaint_closed", order, users, "Its complaint was closed, still running", actor)


def record(order: WorkOrder, action: str, actor, note: str = "") -> None:
    """History, audit and a message to the admins' open screens. Inside the transaction."""
    WorkOrderEvent.objects.create(
        society=order.society, work_order=order, action=action, by=actor, note=note
    )
    record_audit(
        action=f"work_order_{action}", entity=order, actor=actor,
        new_values={"status": order.status, "budget": str(order.budget)},
        organization_id=order.organization_id, society_id=order.society_id,
    )
    # On the complaints socket: its society group holds the admins, never residents.
    data = {"workOrderId": order.pk, "societyId": order.society_id, "status": str(order.status)}
    publish(f"work_order_{action}", data, [society_group(order.society_id, COMPLAINTS)])


def tell(event: str, order: WorkOrder, users: list, body: str, actor) -> None:
    """A push to those who have something to do; never to whoever did it."""
    users = [u for u in users if u and u != actor.pk]
    data = {"workOrderId": order.pk, "societyId": order.society_id}
    publish(event, data, [], users=users, title="Work order", body=f"{body}: {order.title}")


def worker_of(order: WorkOrder) -> int | None:
    person = order.assigned_staff or order.assigned_provider
    return person.user_id if person else None
