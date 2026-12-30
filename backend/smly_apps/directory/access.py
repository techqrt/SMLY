"""The directory is for the people of a society: residents, guards and those who keep it."""
from rest_framework.request import Request

from smly.constants import Roles
from smly_apps.access.permission_registry import Perm
from smly_apps.common.permissions import IsMember
from smly_apps.common.tenancy import TenantScope
from smly_apps.residents.access import current_occupancies


def managed_societies(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.directory_manage,)).society_ids


def readable_societies(scope: TenantScope, user) -> frozenset:
    guarded = scope.restrict_to_roles((Roles.guard,)).society_ids
    lived_in = current_occupancies(user, scope.society_ids).values_list("society_id", flat=True)
    return managed_societies(scope) | guarded | frozenset(lived_in)


class CanManageContacts(IsMember):
    """Everyone in the directory reads; writing needs `directory.manage`."""

    def has_permission(self, request: Request, view) -> bool:
        if not super().has_permission(request, view):
            return False
        if request.method == "GET":
            return True
        return bool(request.scope.restrict_to_permissions((Perm.directory_manage,)).grants)
