"""Who may see or change what, beyond the permission codes: residents and their own flats."""
from django.db.models import Q, QuerySet
from rest_framework.request import Request

from smly_apps.access.permission_registry import Perm
from smly_apps.common.permissions import IsMember
from smly_apps.common.tenancy import TenantScope
from smly_apps.residents.models import Occupancy
from smly_apps.units.models import Flat


def allows(scope: TenantScope, permission: str, society_id: int) -> bool:
    return society_id in scope.restrict_to_permissions((permission,)).society_ids


def current_occupancies(user, society_ids) -> QuerySet:
    return Occupancy.objects.filter(
        resident__user=user, resident__is_active=True, society_id__in=society_ids, end_date__isnull=True
    )


def visible_flats(scope: TenantScope, user) -> QuerySet:
    """All flats of the societies where `unit.view` is held, plus the caller's own flats."""
    viewable = scope.restrict_to_permissions((Perm.unit_view,)).society_ids
    own = current_occupancies(user, scope.society_ids).values("flat_id")
    return Flat.objects.filter(Q(society_id__in=viewable) | Q(pk__in=own))


class CanViewFlats(IsMember):
    """`unit.view` somewhere, or a flat of one's own."""

    def has_permission(self, request: Request, view) -> bool:
        if not super().has_permission(request, view):
            return False
        if request.scope.restrict_to_permissions((Perm.unit_view,)).grants:
            return True
        return current_occupancies(request.user, request.scope.society_ids).exists()
