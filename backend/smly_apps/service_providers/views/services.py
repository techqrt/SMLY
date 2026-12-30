from django.db import transaction
from django.db.models import Q
from django.http import Http404
from rest_framework import status
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.common.exceptions import Conflict
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.views.common import money_rows
from smly_apps.organizations.views.common import apply_changes
from smly_apps.service_providers.access import full_societies, visible_providers
from smly_apps.service_providers.dataclasses.request import CreateServiceRequest
from smly_apps.service_providers.models import ProviderService, ServiceCategory
from smly_apps.service_providers.views.common import audit
from smly_apps.service_providers.views.providers import ProviderView

COLUMNS = {
    "id": "serviceId",
    "provider_id": "providerId",
    "category_id": "categoryId",
    "category__name": "categoryName",
    "name": "name",
    "description": "description",
    "price": "price",
    "price_unit": "priceUnit",
    "is_active": "isActive",
}


class ServiceView:
    data_get = "Data fetched successfully"
    data_create = "Service added successfully"
    data_update = "Service updated successfully"
    data_delete = "Service deactivated successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope, user, provider_id: int) -> Response:
        if not visible_providers(scope, user).filter(pk=provider_id).exists():
            raise Http404
        # Withdrawn services are for managers and for the provider whose they are.
        queryset = ProviderService.objects.filter(provider_id=provider_id).filter(
            Q(is_active=True) | Q(society_id__in=full_societies(scope)) | Q(provider__user=user)
        )
        queryset = apply_list_params(queryset.order_by("name", "pk"), params, search_fields=("name",))
        rows, meta = paginate(queryset.values(*COLUMNS), params)
        return success_response(self.data_get, {"data": money_rows(rows, COLUMNS, params.values), **meta})

    def create_extract(
        self, params: CreateServiceRequest, scope: TenantScope, actor, provider_id: int
    ) -> Response:
        with transaction.atomic():
            provider = ProviderView.locked(scope, provider_id)
            if not provider.is_active:
                raise Conflict(Constants.provider_inactive)
            self._check_category(provider.society_id, params.category_id)
            row = ProviderService.objects.create(society=provider.society, provider=provider, **vars(params))
            audit("provider_service_added", row, actor, {"provider_id": provider.pk, "name": row.name})
        return success_response(self.data_create, self._data(row), status.HTTP_201_CREATED)

    def update_extract(
        self, changes: dict, scope: TenantScope, actor, service_id: int, message: str = ""
    ) -> Response:
        with transaction.atomic():
            found = ProviderService.objects.filter(society_id__in=full_societies(scope), pk=service_id).first()
            if found is None:
                raise Http404
            ProviderView.locked(scope, found.provider_id)
            row = ProviderService.objects.get(pk=service_id)
            if changes.get("category_id", row.category_id) != row.category_id:
                self._check_category(row.society_id, changes["category_id"])
            apply_changes(
                row, changes, actor, "provider_service_updated",
                organization_id=row.organization_id, society_id=row.society_id,
            )
        return success_response(message or self.data_update, self._data(row))

    @staticmethod
    def _check_category(society_id: int, category_id: int) -> None:
        category = ServiceCategory.objects.filter(pk=category_id, society_id=society_id).first()
        if category is None:
            raise Http404
        if not category.is_active:
            raise Conflict(Constants.category_inactive)

    @staticmethod
    def _data(row: ProviderService) -> dict:
        return money_rows(list(ProviderService.objects.filter(pk=row.pk).values(*COLUMNS)), COLUMNS)[0]
