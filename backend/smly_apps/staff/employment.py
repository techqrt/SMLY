"""Hiring and leaving, and the sign-in role that follows. Call inside a transaction with the society lock."""
from datetime import date

from smly.constants import Roles
from smly_apps.access.holders import holders_of
from smly_apps.access.models import Membership, Role
from smly_apps.access.permission_registry import Perm
from smly_apps.accounts.models import UserSession
from smly_apps.attendance.release import close_staff_attendance
from smly_apps.audit.writer import record_audit
from smly_apps.complaints.release import release
from smly_apps.notifications.events import publish
from smly_apps.work_orders.release import release as release_orders
from smly_apps.security.roster import cancel_future_shifts, close_open_shifts
from smly_apps.staff.models import Staff


def hire(society, actor, **fields) -> Staff:
    staff = Staff.objects.create(society=society, **fields)
    audit("staff_added", staff, actor, {"staff_type": staff.staff_type, "name": staff.name})
    sync_staff_role(staff)
    return staff


def leave(staff: Staff, on: date, actor) -> None:
    staff.left_on = max(on, staff.joined_on)
    staff.save(update_fields=["left_on", "updated_at"])
    audit("staff_left", staff, actor, {"left_on": staff.left_on})
    cancel_future_shifts(staff, actor)
    close_open_shifts(staff, actor)
    close_staff_attendance(staff, actor)
    # Work orders first: finishing one also touches its complaint, in that order.
    orders = release_orders(actor, assigned_staff=staff)
    complaints = release(actor, assigned_staff=staff)
    sync_staff_role(staff)
    _sign_out_if_nothing_left(staff)
    if orders or complaints:
        _tell_released(staff, complaints, orders)


def _sign_out_if_nothing_left(staff: Staff) -> None:
    """The number may pass to someone else, who would get this account and any app still signed in."""
    if staff.user_id and not Membership.objects.filter(user_id=staff.user_id, is_active=True).exists():
        UserSession.revoke(UserSession.objects.filter(user_id=staff.user_id))


def _tell_released(staff: Staff, complaints: int, orders: int) -> None:
    admins = {*holders_of(staff.society_id, Perm.complaint_manage), *holders_of(staff.society_id, Perm.work_manage)}
    publish(
        "work_released", {"societyId": staff.society_id, "staffId": staff.pk}, [], users=list(admins),
        title="Work unassigned",
        body=f"{staff.name} left. Needs someone new: {complaints} complaint(s), {orders} work order(s)",
    )


def sync_staff_role(staff: Staff) -> None:
    """Guards hold the guard role, other staff the staff role, and only while employed."""
    if staff.user_id is None:
        return
    current = Staff.objects.filter(society_id=staff.society_id, user_id=staff.user_id, left_on__isnull=True)
    for code, held_by in (
        (Roles.guard, current.filter(staff_type=Staff.Type.GUARD)),
        (Roles.staff, current.exclude(staff_type=Staff.Type.GUARD)),
    ):
        _set_role(staff, code, held_by.exists())


def _set_role(staff: Staff, code: str, wanted: bool) -> None:
    role = Role.objects.get(code=code)
    held = Membership.objects.filter(user_id=staff.user_id, society_id=staff.society_id, role=role)
    membership = held.order_by("-is_active", "-pk").first()
    if not wanted:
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
