"""Starting and ending occupancies, and the roles that follow them.

Call inside a transaction that holds the society lock.
"""
from datetime import date, datetime
from zoneinfo import ZoneInfo

from rest_framework.exceptions import ValidationError

from smly.constants import Constants, Roles
from smly_apps.access.models import Membership, Role
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.organizations.models import Society
from smly_apps.organizations.settings_registry import effective_settings
from smly_apps.residents.models import Occupancy, Resident
from smly_apps.units.models import Flat

ROLE_FOR_RELATION = {
    Occupancy.Relation.OWNER: Roles.owner,
    Occupancy.Relation.TENANT: Roles.tenant,
    Occupancy.Relation.FAMILY: Roles.family_member,
}


def today(society: Society) -> date:
    """The date where the society is, not where the server is."""
    zone = effective_settings(society.organization.settings, society.settings)["timezone"]
    return datetime.now(ZoneInfo(zone)).date()


def past_date(society: Society, value: date | None, field: str = "start_date") -> date:
    now = today(society)
    if value and value > now:
        raise ValidationError({field: "The date cannot be in the future"})
    return value or now


def occupy(resident: Resident, flat: Flat, actor, **fields) -> Occupancy:
    if not flat.is_active:
        raise Conflict(Constants.flat_inactive)
    if Occupancy.objects.filter(resident=resident, flat=flat, end_date__isnull=True).exists():
        raise Conflict(Constants.already_in_flat)
    if not resident.is_active:
        resident.is_active = True
        resident.save(update_fields=["is_active", "updated_at"])
    if "entered_name" not in fields:
        earlier = resident.occupancies.order_by("-pk").values("entered_name", "entered_contact").first()
        fields.update(earlier)
    occupancy = Occupancy.objects.create(society=resident.society, resident=resident, flat=flat, **fields)
    _audit("occupancy_started", occupancy, actor, {"flat_id": flat.pk, "relation": occupancy.relation})
    sync_roles(resident)
    return occupancy


def end(occupancy: Occupancy, on: date, actor) -> None:
    """Ends one current occupancy and the family it sponsors."""
    for member in occupancy.family.filter(end_date__isnull=True).select_related("resident"):
        end(member, on, actor)
    occupancy.end_date = max(on, occupancy.start_date)
    occupancy.save(update_fields=["end_date", "updated_at"])
    _audit("occupancy_ended", occupancy, actor, {"flat_id": occupancy.flat_id, "end_date": occupancy.end_date})
    sync_roles(occupancy.resident)


def sync_roles(resident: Resident) -> None:
    """A resident role is held only while a current occupancy in the society needs it."""
    current = Occupancy.objects.filter(resident=resident, end_date__isnull=True).values_list("relation", flat=True)
    needed = {ROLE_FOR_RELATION[relation] for relation in current}
    for role in Role.objects.filter(code__in=ROLE_FOR_RELATION.values()):
        held = Membership.objects.filter(user_id=resident.user_id, society_id=resident.society_id, role=role)
        membership = held.order_by("-is_active", "-pk").first()
        if role.code not in needed:
            if membership and membership.is_active:
                membership.deactivate()
            continue
        if membership is None:
            membership = Membership(
                user_id=resident.user_id,
                organization_id=resident.organization_id,
                society=resident.society,
                role=role,
            )
        membership.is_active = True
        membership.save()


def _audit(action: str, occupancy: Occupancy, actor, values: dict) -> None:
    record_audit(
        action=action,
        entity=occupancy,
        actor=actor,
        organization_id=occupancy.organization_id,
        society_id=occupancy.society_id,
        new_values={**values, "resident_id": occupancy.resident_id},
    )
