from django.db.models import Q, QuerySet

from smly_apps.access.permission_registry import Perm
from smly_apps.common.permissions import IsMember
from smly_apps.common.tenancy import TenantScope
from smly_apps.parking.models import ParkingAllocation
from smly_apps.residents.access import current_occupancies
from smly_apps.visitors.access import staff_societies


def full_societies(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.parking_view, Perm.parking_manage)).society_ids


def managed_societies(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.parking_manage,)).society_ids


def visible_allocations(scope: TenantScope, user) -> QuerySet:
    """Residents, owner and tenant alike, see what their flats hold now."""
    homes = current_occupancies(user, scope.society_ids).values("flat_id")
    return ParkingAllocation.objects.filter(
        Q(society_id__in=full_societies(scope)) | Q(flat_id__in=homes, ended_at__isnull=True)
    )


class CanRead(IsMember):
    """A parking or visitor permission, or a flat one holds."""

    def has_permission(self, request, view) -> bool:
        if not super().has_permission(request, view):
            return False
        scope = request.scope
        if full_societies(scope) or staff_societies(scope):
            return True
        return current_occupancies(request.user, scope.society_ids).exists()
