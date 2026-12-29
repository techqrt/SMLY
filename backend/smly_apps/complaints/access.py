"""Who sees which complaint.

Admins see all. Residents see their flat's from the day they moved in, and every common-area one.
Staff and providers see what is assigned to them.
"""
from django.db.models import Q, QuerySet

from smly_apps.access.models import Membership, RolePermission
from smly_apps.access.permission_registry import Perm
from smly_apps.common.tenancy import TenantScope
from smly_apps.complaints.models import Complaint
from smly_apps.visitors.access import resident_visits, viewer_occupancies


def full_societies(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.complaint_view, Perm.complaint_manage)).society_ids


def managed_societies(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.complaint_manage,)).society_ids


def resident_societies(scope: TenantScope, user) -> frozenset:
    return frozenset(viewer_occupancies(user, scope.society_ids).values_list("society_id", flat=True))


def assigned_to(scope: TenantScope, user) -> Q:
    """The caller's own work as staff or provider."""
    return Q(society_id__in=scope.society_ids) & (
        Q(assigned_staff__user=user, assigned_staff__left_on__isnull=True)
        | Q(assigned_provider__user=user, assigned_provider__is_active=True)
    )


def visible_complaints(scope: TenantScope, user) -> QuerySet:
    return Complaint.objects.filter(
        Q(society_id__in=full_societies(scope))
        | resident_visits(viewer_occupancies(user, scope.society_ids))
        | Q(flat__isnull=True, society_id__in=resident_societies(scope, user))
        | assigned_to(scope, user)
    )


def admins_of(society_id: int) -> list:
    roles = RolePermission.objects.filter(permission__code=Perm.complaint_manage).values("role_id")
    return list(
        Membership.objects.filter(
            society_id=society_id, role_id__in=roles, is_active=True, user__is_active=True
        ).values_list("user_id", flat=True)
    )
