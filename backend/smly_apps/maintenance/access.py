"""Which bills a resident sees: owners all of their flat's, tenants from the month they moved in,
family who may pay bills what their sponsor sees, and nobody after moving out."""
from django.db.models import Q, QuerySet
from rest_framework.request import Request

from smly_apps.common.permissions import IsMember
from smly_apps.common.tenancy import TenantScope
from smly_apps.maintenance.billing import month_start
from smly_apps.maintenance.models import Bill
from smly_apps.residents.access import current_occupancies
from smly_apps.residents.models import Occupancy


def resident_filter(scope: TenantScope, user) -> Q | None:
    condition = None
    for occupancy in current_occupancies(user, scope.society_ids).select_related("sponsor"):
        basis = occupancy
        if occupancy.relation == Occupancy.Relation.FAMILY:
            basis = occupancy.sponsor
            if not occupancy.can_pay_bills or basis.end_date is not None:
                continue
        one = Q(flat_id=occupancy.flat_id)
        if basis.relation == Occupancy.Relation.TENANT:
            one &= Q(period__gte=month_start(basis.start_date))
        condition = one if condition is None else condition | one
    return condition


def resident_bills(scope: TenantScope, user) -> QuerySet:
    condition = resident_filter(scope, user)
    return Bill.objects.none() if condition is None else Bill.objects.filter(condition)


class CanViewOwnBills(IsMember):
    def has_permission(self, request: Request, view) -> bool:
        return super().has_permission(request, view) and resident_filter(request.scope, request.user) is not None
