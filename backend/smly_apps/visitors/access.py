"""Which flats a resident answers for, and which visits each caller sees."""
import datetime as dt

from django.db.models import Q, QuerySet
from rest_framework.request import Request

from smly_apps.access.permission_registry import Perm
from smly_apps.common.permissions import IsMember
from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.dates import zone_of
from smly_apps.residents.access import current_occupancies
from smly_apps.residents.models import Occupancy
from smly_apps.visitors.models import Visit

Relation = Occupancy.Relation
FLAGGED_FAMILY = Q(relation=Relation.FAMILY, can_approve_visitors=True)
# Owners and tenants who live there, and family members given the right.
APPROVERS = Q(relation__in=(Relation.OWNER, Relation.TENANT), lives_here=True) | FLAGGED_FAMILY
# Seeing is a little wider: any family member living there. A landlord living elsewhere sees nothing.
VIEWERS = Q(lives_here=True) | FLAGGED_FAMILY


def approver_occupancies(user, society_ids) -> QuerySet:
    return current_occupancies(user, society_ids).filter(APPROVERS)


def viewer_occupancies(user, society_ids) -> QuerySet:
    return current_occupancies(user, society_ids).filter(VIEWERS)


def _users_of(flat_id: int, who: Q) -> list:
    return list(
        Occupancy.objects.filter(
            who, flat_id=flat_id, end_date__isnull=True, resident__is_active=True,
            resident__user__is_active=True,
        ).values_list("resident__user_id", flat=True)
    )


def approvers_of(flat_id: int) -> list:
    return _users_of(flat_id, APPROVERS)


def viewers_of(flat_id: int) -> list:
    """Everyone living in the flat, and family members given the approval right."""
    return _users_of(flat_id, VIEWERS)


def staff_societies(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.visitor_view,)).society_ids


def resident_visits(occupancies: QuerySet) -> Q:
    """Each flat from the day the person moved in; added that same day, from when they were added."""
    query = Q(pk__in=[])
    for row in occupancies.select_related("society__organization"):
        zone = zone_of(row.society)
        since = dt.datetime.combine(row.start_date, dt.time.min, zone)
        if row.created_at.astimezone(zone).date() == row.start_date:
            since = row.created_at  # earlier that day the flat may still have been someone else's
        query |= Q(flat_id=row.flat_id, created_at__gte=since)
    return query


def visible_visits(scope: TenantScope, user) -> QuerySet:
    own = resident_visits(viewer_occupancies(user, scope.society_ids))
    return Visit.objects.filter(Q(society_id__in=staff_societies(scope)) | own)


def _member_with(check) -> type:
    class Allowed(IsMember):
        def has_permission(self, request: Request, view) -> bool:
            if not super().has_permission(request, view):
                return False
            return check(request.scope, request.user)

    return Allowed


CanSeeVisits = _member_with(
    lambda scope, user: bool(staff_societies(scope)) or viewer_occupancies(user, scope.society_ids).exists()
)
"""`visitor.view`, or a flat one lives in."""
IsViewingResident = _member_with(lambda scope, user: viewer_occupancies(user, scope.society_ids).exists())
IsApprovingResident = _member_with(lambda scope, user: approver_occupancies(user, scope.society_ids).exists())
