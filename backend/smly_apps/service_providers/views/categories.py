from django.db import transaction
from django.http import Http404
from rest_framework import status
from rest_framework.response import Response

from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.views.common import apply_changes
from smly_apps.service_providers.access import full_societies
from smly_apps.service_providers.dataclasses.request import CreateCategoryRequest
from smly_apps.service_providers.models import ServiceCategory
from smly_apps.service_providers.views.common import audit
from smly_apps.units.views.common import lock_society

COLUMNS = {"id": "categoryId", "society_id": "societyId", "name": "name", "is_active": "isActive"}


class CategoryView:
    data_get = "Data fetched successfully"
    data_create = "Category created successfully"
    data_update = "Category updated successfully"
    data_delete = "Category deactivated successfully"

    @staticmethod
    def visible(scope: TenantScope):
        rows = ServiceCategory.objects.for_scope(scope)
        managed = full_societies(scope)
        return rows.filter(is_active=True) | rows.filter(society_id__in=managed)

    def get_all_extract(self, params: GetAll, scope: TenantScope) -> Response:
        queryset = apply_list_params(self.visible(scope).order_by("name", "pk"), params, search_fields=("name",))
        rows, meta = paginate(queryset.values(*COLUMNS), params)
        return success_response(self.data_get, {"data": map_rows(rows, COLUMNS, params.values), **meta})

    def get_extract(self, scope: TenantScope, category_id: int) -> Response:
        return success_response(self.data_get, self._data(self._find(self.visible(scope), category_id)))

    def create_extract(self, params: CreateCategoryRequest, scope: TenantScope, actor) -> Response:
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            row = ServiceCategory.objects.create(society=society, name=params.name)
            audit("service_category_created", row, actor, {"name": row.name})
        return success_response(self.data_create, self._data(row), status.HTTP_201_CREATED)

    def update_extract(
        self, changes: dict, scope: TenantScope, actor, category_id: int, message: str = ""
    ) -> Response:
        with transaction.atomic():
            row = self._find(ServiceCategory.objects.for_scope(scope), category_id)
            lock_society(scope, row.society_id)
            row.refresh_from_db()
            apply_changes(
                row, changes, actor, "service_category_updated",
                organization_id=row.organization_id, society_id=row.society_id,
            )
        return success_response(message or self.data_update, self._data(row))

    @staticmethod
    def _find(queryset, category_id: int) -> ServiceCategory:
        row = queryset.filter(pk=category_id).first()
        if row is None:
            raise Http404
        return row

    @staticmethod
    def _data(row: ServiceCategory) -> dict:
        return map_rows(list(ServiceCategory.objects.filter(pk=row.pk).values(*COLUMNS)), COLUMNS)[0]
