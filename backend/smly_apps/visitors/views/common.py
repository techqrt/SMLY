import hashlib
import json
import uuid

from rest_framework.exceptions import ValidationError

from smly.constants import Constants
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.files import LINK_SECONDS, make_token
from smly_apps.common.mapper import map_rows
from smly_apps.notifications.events import (
    APPROVALS,
    GUARD,
    VISITORS,
    flat_group,
    publish,
    society_group,
)
from smly_apps.visitors.access import approvers_of
from smly_apps.visitors.expiry import OPEN, lapsed
from smly_apps.visitors.models import Visit, VisitDocument

SALT = "visitor-file"

PUBLIC_COLUMNS = {
    "id": "visitId",
    "society_id": "societyId",
    "flat_id": "flatId",
    "flat__number": "flatNumber",
    "flat__building__name": "buildingName",
    "gate_id": "gateId",
    "name": "name",
    "phone": "phone",
    "purpose": "purpose",
    "people": "people",
    "status": "status",
    "invitation_id": "invitationId",
    "decided_at": "decidedAt",
    "checked_in_at": "checkedInAt",
    "checked_out_at": "checkedOutAt",
    "created_at": "createdAt",
    "closed_automatically": "closedAutomatically",
}
# Residents never see account names (ADR 035).
STAFF_COLUMNS = {**PUBLIC_COLUMNS, "registered_by__name": "registeredBy", "decided_by__name": "decidedBy"}


def visit_rows(ids: list, staff_of: frozenset, manager_of: frozenset = frozenset(), values: str = "") -> list:
    """In the order of `ids`."""
    found = {r["id"]: r for r in Visit.objects.filter(pk__in=ids).values(*STAFF_COLUMNS, "photo", "photo_hidden_at")}
    documents: dict = {}
    for row in VisitDocument.objects.filter(visit_id__in=ids, society_id__in=manager_of, hidden_at__isnull=True).order_by("pk"):
        documents.setdefault(row.visit_id, []).append(
            {"documentId": row.pk, "contentType": row.content_type, "size": row.size}
        )
    result = []
    for pk in ids:
        row = found[pk]
        columns = STAFF_COLUMNS if row["society_id"] in staff_of else PUBLIC_COLUMNS
        data = map_rows([{name: row[name] for name in columns}], columns, values)[0]
        if not values:
            data["hasPhoto"] = bool(row["photo"]) and not row["photo_hidden_at"]
            data["expired"] = row["status"] in OPEN and lapsed(row["created_at"])
            if row["society_id"] in manager_of:
                data["documents"] = documents.get(pk, [])
        result.append(data)
    return result


def request_digest(key: str, params) -> str:
    """Of what was asked, so the same key cannot stand for something else."""
    if len(key) > 80:
        raise ValidationError({"Idempotency-Key": "At most 80 characters"})
    sent = [str(value) for name, value in sorted(vars(params).items()) if name != "confirm"]
    return hashlib.sha256(json.dumps(sent).encode()).hexdigest()


def earlier_entry(model, society, actor, key: str, digest: str):
    """What this person already registered with the key, if anything."""
    if not key:
        return None
    row = model.objects.filter(society=society, registered_by=actor, idempotency_key=key).first()
    if row and row.request_hash != digest:
        raise Conflict(Constants.request_key_reused)
    return row


def audit(action: str, row, actor, new: dict, old: dict | None = None) -> None:
    record_audit(
        action=action, entity=row, actor=actor, new_values=new, old_values=old,
        organization_id=row.organization_id, society_id=row.society_id,
    )


def announce(event: str, visit: Visit, users: list = (), body: str = "") -> None:
    """To the gate and the flat. Pending visits also go to the approval sockets."""
    groups = [society_group(visit.society_id, VISITORS), flat_group(visit.flat_id, VISITORS)]
    if event in ("visit_registered", "visit_approved", "visit_rejected", "visit_cancelled"):
        groups += [society_group(visit.society_id, APPROVALS), flat_group(visit.flat_id, APPROVALS)]
    if event in ("visit_checked_in", "visit_checked_out"):
        groups.append(society_group(visit.society_id, GUARD))
    data = {"visitId": visit.pk, "societyId": visit.society_id, "flatId": visit.flat_id}
    # A visit waiting for an answer is pushed whatever the person chose.
    required = event == "visit_registered" and visit.status == Visit.Status.PENDING
    publish(event, data, groups, users=users, title="Visitor", body=body, required=required)


def residents(visit: Visit) -> list:
    return approvers_of(visit.flat_id)


def signed_link(kind: str, pk: int, user, **extra) -> dict:
    token = make_token(SALT, {"kind": kind, "file": pk, "user": user.pk, **extra})
    return {"url": f"/api/v1/visitors/files/{token}/", "expiresIn": LINK_SECONDS}


def stored_name(suffix: str) -> str:
    return f"{uuid.uuid4().hex}{suffix}"
