"""Residents see every approved expense of a society where they currently have a flat."""
from django.db.models import Q, QuerySet
from rest_framework.request import Request

from smly_apps.access.permission_registry import Perm
from smly_apps.common.permissions import IsMember
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.models import Expense
from smly_apps.residents.access import current_occupancies


def staff_societies(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.finance_view,)).society_ids


def resident_societies(scope: TenantScope, user) -> frozenset:
    return frozenset(current_occupancies(user, scope.society_ids).values_list("society_id", flat=True))


def visible_expenses(scope: TenantScope, user) -> QuerySet:
    return Expense.objects.filter(
        Q(society_id__in=staff_societies(scope))
        | Q(society_id__in=resident_societies(scope, user), status=Expense.Status.APPROVED)
    )


class CanSeeFinance(IsMember):
    """`finance.view`, or a flat of one's own."""

    def has_permission(self, request: Request, view) -> bool:
        if not super().has_permission(request, view):
            return False
        return bool(staff_societies(request.scope) or resident_societies(request.scope, request.user))
