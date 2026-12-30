import unicodedata

from django.db import transaction
from django.http import Http404
from rest_framework import status
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.accounts.provisioning import find_or_create_user
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.complaints.release import release
from smly_apps.work_orders.release import release as release_orders
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.views.common import apply_changes
from smly_apps.service_providers.access import full_societies, visible_providers
from smly_apps.service_providers.dataclasses.request import CreateProviderRequest
from smly_apps.service_providers.membership import sync_provider_role
from smly_apps.service_providers.models import ProviderService, ServiceBooking, ServiceProvider
from smly_apps.service_providers.release import PROVIDER_GONE, cancel_open
from smly_apps.service_providers.views.common import audit
from smly_apps.service_providers.views.reviews import hidden_counts, ratings
from smly_apps.units.views.common import lock_society

COLUMNS = {
    "id": "providerId",
    "society_id": "societyId",
    "business_name": "businessName",
    "contact_person": "contactPerson",
    "phone": "phone",
    "email": "email",
    "address": "address",
    "service_area": "serviceArea",
    "is_active": "isActive",
}
CATEGORY_FILTER = "services__category_id__exact"


def _plain(name: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", name).casefold().split())


def _require_free_phone(society_id: int, user_id: int) -> None:
    if ServiceProvider.objects.filter(society_id=society_id, user_id=user_id, is_active=True).exists():
        raise Conflict(Constants.provider_phone_active)


class ProviderView:
    data_get = "Data fetched successfully"
    data_create = "Provider added successfully"
    data_update = "Provider updated successfully"
    data_delete = "Provider deactivated successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope, user) -> Response:
        queryset = visible_providers(scope, user)
        if params.filter_key == CATEGORY_FILTER and params.filter_value.isdigit():
            offering = ProviderService.objects.filter(category_id=int(params.filter_value), is_active=True)
            queryset = queryset.filter(pk__in=offering.values("provider_id"))
            params.filter_key = ""
        queryset = apply_list_params(
            queryset.order_by("business_name", "pk"), params,
            search_fields=("business_name", "contact_person", "phone", "service_area"),
        )
        rows, meta = paginate(queryset.values(*COLUMNS), params)
        data = map_rows(rows, COLUMNS, params.values)
        if not params.values:
            self._add_ratings(data)
        return success_response(self.data_get, {"data": data, **meta})

    def get_extract(self, scope: TenantScope, user, provider_id: int) -> Response:
        if not visible_providers(scope, user).filter(pk=provider_id).exists():
            raise Http404
        return success_response(self.data_get, self._data(provider_id))

    def create_extract(self, params: CreateProviderRequest, scope: TenantScope, actor) -> Response:
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            user = find_or_create_user(params.phone, params.contact_person)
            fields = vars(params).copy()
            del fields["society_id"], fields["confirm"]
            _require_free_phone(society.pk, user.pk)
            listed = ServiceProvider.objects.filter(society=society, is_active=True)
            names = {_plain(name) for name in listed.values_list("business_name", flat=True)}
            if _plain(params.business_name) in names and not params.confirm:
                raise Conflict(Constants.provider_name_exists)
            row = ServiceProvider.objects.create(society=society, user=user, **fields)
            sync_provider_role(row)
            audit("provider_added", row, actor, {"business_name": row.business_name})
        return success_response(self.data_create, self._data(row.pk), status.HTTP_201_CREATED)

    def update_extract(
        self, changes: dict, scope: TenantScope, actor, provider_id: int, message: str = ""
    ) -> Response:
        with transaction.atomic():
            row = self.locked(scope, provider_id)
            if changes.get("is_active") and not row.is_active:
                # Refuses a deactivated account, as adding does.
                find_or_create_user(row.phone, row.contact_person)
                _require_free_phone(row.society_id, row.user_id)
            apply_changes(
                row, changes, actor, "provider_updated",
                organization_id=row.organization_id, society_id=row.society_id,
            )
            if not row.is_active:
                cancel_open(ServiceBooking.objects.filter(provider=row), PROVIDER_GONE, actor)
                release_orders(actor, assigned_provider=row)
                release(actor, assigned_provider=row)
            sync_provider_role(row)
        return success_response(message or self.data_update, self._data(row.pk))

    @staticmethod
    def locked(scope: TenantScope, provider_id: int) -> ServiceProvider:
        """Takes the society lock. `scope` must already be narrowed to managers."""
        rows = ServiceProvider.objects.filter(society_id__in=full_societies(scope), pk=provider_id)
        row = rows.first()
        if row is None:
            raise Http404
        lock_society(scope, row.society_id)
        return rows.select_related("society").get()

    @staticmethod
    def _add_ratings(data: list) -> None:
        ids = [row["providerId"] for row in data]
        found, hidden = ratings(ids), hidden_counts(ids)
        for row in data:
            row["averageRating"], row["reviewCount"] = found.get(row["providerId"], (None, 0))
            row["hiddenReviewCount"] = hidden.get(row["providerId"], 0)

    def _data(self, provider_id: int) -> dict:
        data = map_rows(list(ServiceProvider.objects.filter(pk=provider_id).values(*COLUMNS)), COLUMNS)
        self._add_ratings(data)
        return data[0]


def end_provider(row: ServiceProvider, actor) -> None:
    """Deactivates a provider. Call inside a transaction that holds the society lock."""
    apply_changes(
        row, {"is_active": False}, actor, "provider_updated",
        organization_id=row.organization_id, society_id=row.society_id,
    )
    cancel_open(ServiceBooking.objects.filter(provider=row), PROVIDER_GONE, actor)
    release_orders(actor, assigned_provider=row)
    release(actor, assigned_provider=row)
    sync_provider_role(row)
