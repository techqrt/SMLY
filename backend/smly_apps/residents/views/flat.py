"""Who is in a flat, who was, and how many flats are occupied."""
from django.db.models import Count, Exists, OuterRef, Q
from django.http import Http404
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.residents.access import allows, current_occupancies
from smly_apps.residents.dataclasses.request import SummaryRequest
from smly_apps.residents.models import Occupancy
from smly_apps.residents.views.common import (
    BASIC_COLUMNS,
    OCCUPANCY_COLUMNS,
    occupancy_rows,
    phone_and_email,
)
from smly_apps.residents.views.resident import find_flat
from smly_apps.units.models import Flat


class FlatOccupancyView:
    data_get = "Data fetched successfully"

    def residents_extract(self, scope: TenantScope, user, flat_id: int) -> Response:
        flat = find_flat(scope, flat_id)
        if allows(scope, Perm.resident_view, flat.society_id):
            columns = OCCUPANCY_COLUMNS
        elif current_occupancies(user, scope.society_ids).filter(flat=flat).exists():
            columns = BASIC_COLUMNS
        else:
            raise Http404
        current = Occupancy.objects.filter(flat=flat, end_date__isnull=True).order_by("pk")
        return success_response(self.data_get, occupancy_rows(current, columns))

    def history_extract(self, params: GetAll, scope: TenantScope, flat_id: int) -> Response:
        flat = find_flat(scope, flat_id)
        queryset = apply_list_params(
            Occupancy.objects.filter(flat=flat).order_by("-start_date", "-pk"),
            params,
            search_fields=("entered_name",),
            date_field="start_date",
        )
        queryset = queryset.annotate(**phone_and_email("entered_contact"))
        rows, meta = paginate(queryset.values(*OCCUPANCY_COLUMNS), params)
        data = map_rows(rows, OCCUPANCY_COLUMNS, params.values)
        return success_response(self.data_get, {"data": data, **meta})

    def summary_extract(self, params: SummaryRequest, scope: TenantScope) -> Response:
        flats = Flat.objects.for_scope(scope).filter(is_active=True)
        if params.society_id:
            if params.society_id not in scope.society_ids:
                raise Http404
            flats = flats.filter(society_id=params.society_id)
        if params.building_id:
            flats = flats.filter(building_id=params.building_id)

        current = Occupancy.objects.filter(flat=OuterRef("pk"), end_date__isnull=True)
        counts = (
            flats.annotate(
                rented=Exists(current.filter(relation=Occupancy.Relation.TENANT)),
                owner_home=Exists(current.filter(relation=Occupancy.Relation.OWNER, lives_here=True)),
            )
            .values("society_id")
            .annotate(
                total=Count("pk"),
                rented_count=Count("pk", filter=Q(rented=True)),
                owner_count=Count("pk", filter=Q(rented=False, owner_home=True)),
            )
            .order_by("society_id")
        )
        data = [
            {
                "societyId": row["society_id"],
                "totalFlats": row["total"],
                "rented": row["rented_count"],
                "ownerOccupied": row["owner_count"],
                "vacant": row["total"] - row["rented_count"] - row["owner_count"],
            }
            for row in counts
        ]
        return success_response(self.data_get, data)
