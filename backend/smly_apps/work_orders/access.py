from django.db.models import Q

from smly_apps.access.permission_registry import Perm
from smly_apps.common.tenancy import TenantScope


def viewed_societies(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.work_view, Perm.work_manage, Perm.work_approve)).society_ids


def managed_societies(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.work_manage,)).society_ids


def assigned_to(scope: TenantScope, user) -> Q:
    """The caller's own work as staff or provider."""
    return Q(society_id__in=scope.society_ids) & (
        Q(assigned_staff__user=user, assigned_staff__left_on__isnull=True)
        | Q(assigned_provider__user=user, assigned_provider__is_active=True)
    )
