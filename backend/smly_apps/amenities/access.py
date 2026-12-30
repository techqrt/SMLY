"""Who sees what.

Amenity permissions see all of their society's. A flat's owner and tenant, wherever they live, and
family living there, book for it and see its bookings from the day they moved in.
"""
from django.db.models import Q, QuerySet

from smly_apps.access.permission_registry import Perm
from smly_apps.amenities.models import Amenity, AmenityBooking
from smly_apps.common.permissions import IsMember
from smly_apps.common.tenancy import TenantScope
from smly_apps.residents.access import current_occupancies
from smly_apps.residents.models import Occupancy
from smly_apps.visitors.access import resident_visits

Relation = Occupancy.Relation
BOOKERS = Q(relation__in=(Relation.OWNER, Relation.TENANT)) | Q(lives_here=True)


def full_societies(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.amenity_view, Perm.amenity_manage)).society_ids


def managed_societies(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.amenity_manage,)).society_ids


def booking_occupancies(user, society_ids) -> QuerySet:
    return current_occupancies(user, society_ids).filter(BOOKERS)


def visible_amenities(scope: TenantScope, user) -> QuerySet:
    homes = current_occupancies(user, scope.society_ids).values("society_id")
    return Amenity.objects.filter(
        Q(society_id__in=full_societies(scope)) | Q(society_id__in=homes, is_active=True)
    )


def own_bookings(scope: TenantScope, user) -> Q:
    # The same "from the day they moved in" rule as for a flat's visits.
    return resident_visits(booking_occupancies(user, scope.society_ids))


def visible_bookings(scope: TenantScope, user) -> QuerySet:
    return AmenityBooking.objects.filter(Q(society_id__in=full_societies(scope)) | own_bookings(scope, user))


class CanRead(IsMember):
    """An amenity permission, or a flat one holds. Guards, staff and providers have neither."""

    def has_permission(self, request, view) -> bool:
        if not super().has_permission(request, view):
            return False
        scope = request.scope
        return bool(full_societies(scope)) or current_occupancies(request.user, scope.society_ids).exists()
