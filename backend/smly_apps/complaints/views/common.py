from smly_apps.audit.writer import record_audit
from smly_apps.common.mapper import map_rows
from smly_apps.common.names import known_as
from smly_apps.common.tenancy import TenantScope
from smly_apps.complaints.access import full_societies
from smly_apps.complaints.models import Complaint, ComplaintEvent, ComplaintFile
from smly_apps.notifications.events import (
    COMMON_COMPLAINTS,
    COMPLAINTS,
    flat_group,
    publish,
    society_group,
)

PUBLIC_COLUMNS = {
    "id": "complaintId",
    "society_id": "societyId",
    "number": "number",
    "flat_id": "flatId",
    "flat__number": "flatNumber",
    "flat__building__name": "buildingName",
    "category_id": "categoryId",
    "category__name": "categoryName",
    "title": "title",
    "description": "description",
    "place": "place",
    "priority": "priority",
    "status": "status",
    "completed_at": "completedAt",
    "created_at": "createdAt",
}
# For admins and whoever does the work; residents never see account names (ADR 035).
CONTACT_COLUMNS = {
    **PUBLIC_COLUMNS,
    "raised_by__name": "raisedBy",
    "raised_by__phone": "raisedByPhone",
    "assigned_user_id": "assignedUserId",
    "assigned_user__name": "assignedUser",
    "assigned_staff_id": "assignedStaffId",
    "assigned_staff__name": "assignedStaff",
    "assigned_provider_id": "assignedProviderId",
    "is_hidden": "isHidden",
}
EXTRA = (
    "raised_by_id", "rating", "feedback", "assigned_user_id", "assigned_staff_id", "assigned_staff__user_id",
    "assigned_provider_id", "assigned_provider__user_id", "assigned_provider__business_name",
)


CLOSED = (Complaint.Status.COMPLETED, Complaint.Status.REJECTED, Complaint.Status.CANCELLED)


def rows(ids: list, scope: TenantScope, user, values: str = "") -> list:
    full = full_societies(scope)
    found = {r["id"]: r for r in Complaint.objects.filter(pk__in=ids).values(*CONTACT_COLUMNS, *EXTRA)}
    files: dict = {}
    for row in ComplaintFile.objects.filter(complaint_id__in=ids, removed_at__isnull=True).order_by("pk"):
        files.setdefault(row.complaint_id, []).append(
            {"fileId": row.pk, "contentType": row.content_type, "size": row.size}
        )
    people: dict = {}
    for row in found.values():
        people.setdefault(row["society_id"], set()).update((row["raised_by_id"], row["assigned_user_id"]))
    people = {society: known_as(society, users) for society, users in people.items()}
    result = []
    for pk in ids:
        row = found[pk]
        known = people[row["society_id"]]
        row["raised_by__name"], row["raised_by__phone"] = known[row["raised_by_id"]]
        if row["assigned_user_id"]:
            row["assigned_user__name"] = known[row["assigned_user_id"]][0]
        worker = user.pk in (row["assigned_staff__user_id"], row["assigned_provider__user_id"])
        contact = row["society_id"] in full or worker
        mine = row["raised_by_id"] == user.pk
        # Whoever does the work needs the number only while there is work to do.
        if row["society_id"] not in full and row["status"] in CLOSED:
            row["raised_by__phone"] = None
        columns = CONTACT_COLUMNS if contact else PUBLIC_COLUMNS
        data = map_rows([{name: row[name] for name in columns}], columns, values)[0]
        if not values:
            kinds = (("admin", "assigned_user_id"), ("staff", "assigned_staff_id"),
                     ("provider", "assigned_provider_id"))
            data["assigneeType"] = next((kind for kind, name in kinds if row[name]), None)
            data["providerName"] = row["assigned_provider__business_name"]
            data["mine"] = mine
            # On a common-area complaint the files and the rating are not for the neighbours.
            own = contact or mine or row["flat_id"] is not None
            data["rating"] = row["rating"] if own else None
            data["feedback"] = row["feedback"] if own else ""
            data["files"] = files.get(pk, []) if contact or mine else []
        result.append(data)
    return result


def record(complaint: Complaint, action: str, actor, note: str = "") -> None:
    """History for the people, audit for the record. Inside the transaction."""
    ComplaintEvent.objects.create(
        society=complaint.society, complaint=complaint, action=action, by=actor, note=note
    )
    record_audit(
        action=f"complaint_{action}", entity=complaint, actor=actor, new_values={"status": complaint.status},
        organization_id=complaint.organization_id, society_id=complaint.society_id,
    )


def announce(event: str, complaint: Complaint, users: list, body: str) -> None:
    groups = [society_group(complaint.society_id, COMPLAINTS)]
    data = {"complaintId": complaint.pk, "societyId": complaint.society_id}
    if complaint.flat_id:
        groups.append(flat_group(complaint.flat_id, COMPLAINTS))
        data["flatId"] = complaint.flat_id
    else:
        groups.append(society_group(complaint.society_id, COMMON_COMPLAINTS))
    publish(event, data, groups, users=users, title="Complaint", body=body)


def assignee_user(complaint: Complaint) -> int | None:
    for person in (complaint.assigned_staff, complaint.assigned_provider):
        if person is not None:
            return person.user_id
    return complaint.assigned_user_id
