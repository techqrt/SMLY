import datetime as dt
import uuid

from django.http import Http404
from django.utils import timezone

from smly_apps.access.permission_registry import Perm
from smly_apps.audit.writer import record_audit
from smly_apps.common.files import LINK_SECONDS, make_token
from smly_apps.common.mapper import map_rows
from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.dates import zone_of
from smly_apps.security.models import Gate, GuardShift
from smly_apps.staff.models import Staff

SALT = "security-file"
EARLY = dt.timedelta(minutes=30)
CHECKOUT_GRACE = dt.timedelta(hours=4)
"""How long after a shift ends the guard may still check out."""

SHIFT_COLUMNS = {
    "id": "shiftId",
    "society_id": "societyId",
    "staff_id": "guardId",
    "staff__name": "guardName",
    "gate_id": "gateId",
    "gate__name": "gateName",
    "starts_at": "startsAt",
    "ends_at": "endsAt",
    "checked_in_at": "checkedInAt",
    "checked_out_at": "checkedOutAt",
    "correction_reason": "correctionReason",
}
SHIFT_EXTRA = ("cancelled_at", "check_in_photo")


def shift_status(row: dict, now: dt.datetime) -> str:
    if row["cancelled_at"]:
        return "cancelled"
    if row["checked_out_at"]:
        return "completed"
    if row["checked_in_at"]:
        return "on_duty" if now <= row["ends_at"] else "checkout_missing"
    return "missed" if now > row["ends_at"] else "scheduled"


def shift_rows(ids: list, values: str = "") -> list:
    """In the order of `ids`. Late, missed and on duty are worked out here, not stored."""
    found = {r["id"]: r for r in GuardShift.objects.filter(pk__in=ids).values(*SHIFT_COLUMNS, *SHIFT_EXTRA)}
    now = timezone.now()
    result = []
    for pk in ids:
        row = found[pk]
        data = map_rows([{name: row[name] for name in SHIFT_COLUMNS}], SHIFT_COLUMNS, values)[0]
        if not values:
            data["status"] = shift_status(row, now)
            data["late"] = bool(row["checked_in_at"] and row["checked_in_at"] > row["starts_at"])
            data["hasPhoto"] = bool(row["check_in_photo"])
        result.append(data)
    return result


def local_time(value: dt.datetime | None, society) -> dt.datetime | None:
    """A time sent without a zone is the society's wall clock."""
    if value is None or timezone.is_aware(value):
        return value
    return value.replace(tzinfo=zone_of(society))


def managed(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.security_manage,)).society_ids


def visible_shifts(scope: TenantScope, user):
    """Those who manage see every shift of the society, a guard only their own."""
    everything = GuardShift.objects.for_scope(scope)
    own = everything.filter(staff__user=user, staff__left_on__isnull=True)
    return everything.filter(society_id__in=managed(scope)) | own


def own_shift(scope: TenantScope, user, shift_id: int, lock: bool = False) -> GuardShift:
    queryset = GuardShift.objects.for_scope(scope).filter(
        pk=shift_id, staff__user=user, staff__left_on__isnull=True
    )
    if lock:
        queryset = queryset.select_for_update(of=("self",), no_key=True)
    shift = queryset.first()
    if shift is None:
        raise Http404
    return shift


def current_guard(scope: TenantScope, society_id: int, user) -> bool:
    return Staff.objects.for_scope(scope).filter(
        society_id=society_id, user=user, staff_type=Staff.Type.GUARD, left_on__isnull=True
    ).exists()


def find_gate(society_id: int, gate_id: int) -> Gate:
    gate = Gate.objects.filter(pk=gate_id, society_id=society_id).first()
    if gate is None:
        raise Http404
    return gate


def signed_link(kind: str, pk: int, user) -> dict:
    token = make_token(SALT, {"kind": kind, "file": pk, "user": user.pk})
    return {"url": f"/api/v1/security/files/{token}/", "expiresIn": LINK_SECONDS}


def stored_name(suffix: str) -> str:
    return f"{uuid.uuid4().hex}{suffix}"


def audit(action: str, row, actor, new: dict, old: dict | None = None) -> None:
    record_audit(
        action=action, entity=row, actor=actor, new_values=new, old_values=old,
        organization_id=row.organization_id, society_id=row.society_id,
    )
