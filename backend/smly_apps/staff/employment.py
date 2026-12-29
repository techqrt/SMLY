"""Hiring and leaving, and the guard role that follows. Call inside a transaction with the society lock."""
from datetime import date

from smly.constants import Roles
from smly_apps.access.models import Membership, Role
from smly_apps.audit.writer import record_audit
from smly_apps.security.roster import cancel_future_shifts
from smly_apps.staff.models import Staff


def hire(society, actor, **fields) -> Staff:
    staff = Staff.objects.create(society=society, **fields)
    audit("staff_added", staff, actor, {"staff_type": staff.staff_type, "name": staff.name})
    sync_guard_role(staff)
    return staff


def leave(staff: Staff, on: date, actor) -> None:
    staff.left_on = max(on, staff.joined_on)
    staff.save(update_fields=["left_on", "updated_at"])
    audit("staff_left", staff, actor, {"left_on": staff.left_on})
    cancel_future_shifts(staff, actor)
    sync_guard_role(staff)


def sync_guard_role(staff: Staff) -> None:
    """The guard role is held only while the person is a current guard of the society."""
    if staff.user_id is None:
        return
    employed = Staff.objects.filter(
        society_id=staff.society_id, user_id=staff.user_id, staff_type=Staff.Type.GUARD, left_on__isnull=True
    ).exists()
    role = Role.objects.get(code=Roles.guard)
    held = Membership.objects.filter(user_id=staff.user_id, society_id=staff.society_id, role=role)
    membership = held.order_by("-is_active", "-pk").first()
    if not employed:
        if membership and membership.is_active:
            membership.deactivate()
        return
    if membership is None:
        membership = Membership(
            user_id=staff.user_id, organization_id=staff.organization_id, society=staff.society, role=role
        )
    membership.is_active = True
    membership.save()


def audit(action: str, staff: Staff, actor, values: dict) -> None:
    record_audit(
        action=action,
        entity=staff,
        actor=actor,
        organization_id=staff.organization_id,
        society_id=staff.society_id,
        new_values=values,
    )
