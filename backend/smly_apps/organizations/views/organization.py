from django.db import transaction
from django.http import Http404
from rest_framework.response import Response

from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.currency import check_organization_currency
from smly_apps.organizations.models import Organization
from smly_apps.organizations.settings_registry import effective_settings, merged_settings
from smly_apps.organizations.views.common import apply_changes, check_version

ORGANIZATION_COLUMNS = {
    "id": "organizationId",
    "name": "name",
    "address": "address",
    "contact_phone": "contactPhone",
    "contact_email": "contactEmail",
    "updated_at": "updatedAt",
}


class OrganizationView:
    data_get = "Data fetched successfully"
    data_update = "Organization updated successfully"
    data_settings = "Settings updated successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope) -> Response:
        queryset = apply_list_params(self._own(scope), params, search_fields=("name",))
        rows, meta = paginate(queryset.values(*ORGANIZATION_COLUMNS), params)
        data = map_rows(rows, ORGANIZATION_COLUMNS, params.values)
        return success_response(self.data_get, {"data": data, **meta})

    def get_extract(self, scope: TenantScope, organization_id: int) -> Response:
        row = self._own(scope).filter(pk=organization_id).values(*ORGANIZATION_COLUMNS).first()
        if row is None:
            raise Http404
        return success_response(self.data_get, map_rows([row], ORGANIZATION_COLUMNS)[0])

    def update_extract(self, changes: dict, scope: TenantScope, actor, organization_id: int) -> Response:
        with transaction.atomic():
            organization = self._locked(scope, organization_id)
            check_version(organization, changes)
            apply_changes(organization, changes, actor, "organization_updated", organization_id=organization.pk)
        return self.get_extract(scope, organization_id)

    def get_settings_extract(self, scope: TenantScope) -> Response:
        organization = self._own(scope).order_by("pk").first()
        return success_response(self.data_get, self._settings(organization))

    def update_settings_extract(self, changes: dict, scope: TenantScope, actor) -> Response:
        with transaction.atomic():
            organization = self._locked(scope, min(scope.organization_ids))
            check_version(organization, changes)
            merged = merged_settings(organization.settings, changes)
            check_organization_currency(organization, merged)
            apply_changes(
                organization, {"settings": merged}, actor, "organization_settings_updated",
                organization_id=organization.pk,
            )
        return success_response(self.data_settings, self._settings(organization))

    @staticmethod
    def _settings(organization: Organization) -> dict:
        return {**effective_settings(organization.settings), "updatedAt": organization.updated_at}

    @staticmethod
    def _own(scope: TenantScope):
        return Organization.objects.filter(pk__in=scope.organization_ids)

    def _locked(self, scope: TenantScope, organization_id: int) -> Organization:
        organization = self._own(scope).select_for_update().filter(pk=organization_id).first()
        if organization is None:
            raise Http404
        return organization
