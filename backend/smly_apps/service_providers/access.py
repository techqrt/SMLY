"""Who sees which providers.

Managers see everything. Other people of a society see its active providers. A provider, who
belongs to the society only as one, sees their own record and nobody else's.
"""
from django.db.models import Q, QuerySet

from smly.constants import Roles
from smly_apps.access.permission_registry import Perm
from smly_apps.common.tenancy import TenantScope
from smly_apps.service_providers.models import ServiceProvider

STAFF_PERMISSIONS = (Perm.provider_view, Perm.provider_manage)


def full_societies(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions(STAFF_PERMISSIONS).society_ids


def member_societies(scope: TenantScope) -> frozenset:
    """Where the caller is something other than a provider or hired staff."""
    return frozenset().union(
        *(grant.society_ids for grant in scope.grants if grant.role not in (Roles.service_provider, Roles.staff))
    )


def visible_providers(scope: TenantScope, user) -> QuerySet:
    return ServiceProvider.objects.filter(
        Q(society_id__in=full_societies(scope))
        | Q(society_id__in=member_societies(scope), is_active=True)
        | Q(society_id__in=scope.society_ids, user=user, is_active=True)
    )
