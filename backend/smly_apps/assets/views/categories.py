from django.db import transaction
from django.http import Http404
from rest_framework import status

from smly_apps.assets.access import full_societies, recording_societies
from smly_apps.assets.models import AssetCategory
from smly_apps.audit.writer import record_audit
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.views.common import apply_changes
from smly_apps.units.views.common import lock_society

COLUMNS = {"id": "categoryId", "society_id": "societyId", "name": "name", "is_active": "isActive"}


class CategoryView:
    data_get = "Data fetched successfully"
    data_create = "Category created successfully"
    data_update = "Category updated successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope):
        societies = full_societies(scope) | recording_societies(scope)
        queryset = apply_list_params(
            AssetCategory.objects.filter(society_id__in=societies).order_by("name", "pk"),
            params, search_fields=("name",),
        )
        found, meta = paginate(queryset.values(*COLUMNS), params)
        return success_response(self.data_get, {"data": map_rows(found, COLUMNS, params.values), **meta})

    def create_extract(self, params, scope: TenantScope, actor):
        """`scope` is narrowed to who may manage."""
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            row = AssetCategory.objects.create(society=society, name=params.name)
            record_audit(
                action="asset_category_created", entity=row, actor=actor, new_values={"name": row.name},
                organization_id=row.organization_id, society_id=row.society_id,
            )
        return success_response(self.data_create, self._data(row), status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, category_id: int):
        with transaction.atomic():
            row = AssetCategory.objects.for_scope(scope).filter(pk=category_id).first()
            if row is None:
                raise Http404
            apply_changes(
                row, changes, actor, "asset_category_updated",
                organization_id=row.organization_id, society_id=row.society_id,
            )
        return success_response(self.data_update, self._data(row))

    @staticmethod
    def _data(row: AssetCategory) -> dict:
        return map_rows(list(AssetCategory.objects.filter(pk=row.pk).values(*COLUMNS)), COLUMNS)[0]
