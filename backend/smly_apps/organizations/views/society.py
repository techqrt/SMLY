from datetime import timedelta

from django.db import transaction
from django.db.models import Q, QuerySet
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from smly.constants import Constants, Roles
from smly_apps.access.permission_registry import Perm
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.currency import check_society_currency
from smly_apps.maintenance.models import Bill
from smly_apps.organizations.models import Organization, Society
from smly_apps.organizations.settings_registry import effective_settings, merged_settings
from smly_apps.organizations.views.common import apply_changes, check_version
from smly_apps.payments.models import GatewayTransaction, Refund

SOCIETY_COLUMNS = {
    "id": "societyId",
    "name": "name",
    "code": "code",
    "address": "address",
    "city": "city",
    "state": "state",
    "pincode": "pincode",
    "contact_phone": "contactPhone",
    "contact_email": "contactEmail",
    "is_active": "isActive",
    "created_at": "createdAt",
    "updated_at": "updatedAt",
}
# What `society.update_contact` allows. Everything else needs `society.manage`.
CONTACT_FIELDS = frozenset({"address", "city", "state", "pincode", "contact_phone", "contact_email"})


def rwp_organization_ids(scope: TenantScope) -> set:
    return {grant.organization_id for grant in scope.grants if grant.role == Roles.rwp_super_admin}


def visible_societies(scope: TenantScope) -> QuerySet:
    """RWP sees every society of the organization, deactivated ones too; others their active ones."""
    queryset = Society.objects.filter(
        Q(pk__in=scope.society_ids) | Q(organization_id__in=rwp_organization_ids(scope))
    )
    if scope.selected_society_id:
        queryset = queryset.filter(pk=scope.selected_society_id)
    return queryset


class SocietyView:
    data_get = "Data fetched successfully"
    data_create = "Society created successfully"
    data_update = "Society updated successfully"
    data_delete = "Society deactivated successfully"
    data_settings = "Settings updated successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope) -> Response:
        queryset = apply_list_params(
            visible_societies(scope).order_by("name", "pk"), params, search_fields=("name", "code", "city")
        )
        rows, meta = paginate(queryset.values(*SOCIETY_COLUMNS), params)
        data = map_rows(rows, SOCIETY_COLUMNS, params.values)
        return success_response(self.data_get, {"data": data, **meta})

    def get_extract(self, scope: TenantScope, society_id: int) -> Response:
        return success_response(self.data_get, self._data(self._find(scope, society_id)))

    def create_extract(self, fields: dict, scope: TenantScope, actor) -> Response:
        with transaction.atomic():
            organization_id = min(rwp_organization_ids(scope))
            self._require_new_name(organization_id, fields["name"], fields.get("city", ""))
            society = Society.objects.create(organization_id=organization_id, **fields)
            self._audit("society_created", society, actor, new_values=fields)
        return success_response(self.data_create, self._data(society), status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, society_id: int) -> Response:
        with transaction.atomic():
            if {"name", "city"} & set(changes):
                # The organization first, the same order as an organization settings save.
                self._lock_organization(self._find(scope, society_id).organization_id)
            society = self._find(scope, society_id, lock=True)
            manages = society.organization_id in scope.organization_ids_allowing(Perm.society_manage)
            if not manages and set(changes) - CONTACT_FIELDS - {"confirm", "updated_at"}:
                raise PermissionDenied(Constants.forbidden)
            check_version(society, changes)
            confirmed = changes.pop("confirm", False)
            if changes.get("is_active") is False and society.is_active and not confirmed:
                self._require_no_open_money(society)
            name, city = changes.get("name", society.name), changes.get("city", society.city)
            if (name.lower(), city.lower()) != (society.name.lower(), society.city.lower()):
                self._require_new_name(society.organization_id, name, city, society.pk)
            apply_changes(society, changes, actor, "society_updated", **self._audit_scope(society))
        return success_response(self.data_update, self._data(society))

    def delete_extract(self, confirmed: bool, scope: TenantScope, actor, society_id: int) -> Response:
        with transaction.atomic():
            society = self._find(scope, society_id, lock=True)
            if society.is_active and not confirmed:
                self._require_no_open_money(society)
            apply_changes(society, {"is_active": False}, actor, "society_deactivated", **self._audit_scope(society))
        return success_response(self.data_delete)

    def get_settings_extract(self, scope: TenantScope, society_id: int) -> Response:
        society = self._find(scope, society_id)
        return success_response(self.data_get, self._settings(society))

    def update_settings_extract(self, changes: dict, scope: TenantScope, actor, society_id: int) -> Response:
        with transaction.atomic():
            society = self._find(scope, society_id, lock=True)
            check_version(society, changes)
            merged = merged_settings(society.settings, changes)
            check_society_currency(society, merged)
            apply_changes(
                society, {"settings": merged}, actor, "society_settings_updated", **self._audit_scope(society)
            )
        return success_response(self.data_settings, self._settings(society))

    @staticmethod
    def _require_no_open_money(society: Society) -> None:
        """Deactivating shuts out payers and staff, so money still moving needs a yes."""
        open_bills = (Bill.Status.UNPAID, Bill.Status.PART_PAID)
        recent = timezone.now() - timedelta(days=1)
        found = [
            (Bill.objects.filter(society=society, status__in=open_bills), "unpaid bills"),
            (
                GatewayTransaction.objects.filter(
                    society=society, status=GatewayTransaction.Status.CREATED, created_at__gte=recent
                ),
                "online payments started in the last day",
            ),
            (GatewayTransaction.objects.filter(society=society, unapplied_amount__gt=0), "payments to refund"),
            (Refund.objects.filter(society=society, status=Refund.Status.PENDING), "refunds in progress"),
        ]
        counts = [f"{label}: {count}" for rows, label in found if (count := rows.count())]
        if counts:
            raise Conflict(f"This society has open money ({', '.join(counts)}). Send confirm=true to deactivate it anyway")

    @staticmethod
    def _lock_organization(organization_id: int) -> None:
        Organization.objects.select_for_update(no_key=True).get(pk=organization_id)

    def _require_new_name(self, organization_id: int, name: str, city: str, own_id: int | None = None) -> None:
        """The same name may repeat in another city. Call inside a transaction."""
        self._lock_organization(organization_id)
        same = Society.objects.filter(organization_id=organization_id, name__iexact=name, city__iexact=city)
        if same.exclude(pk=own_id).exists():
            raise Conflict("A society with this name already exists in this city")

    @staticmethod
    def _find(scope: TenantScope, society_id: int, lock: bool = False) -> Society:
        queryset = visible_societies(scope)
        if lock:
            queryset = queryset.select_for_update()
        society = queryset.filter(pk=society_id).first()
        if society is None:
            raise Http404
        return society

    @staticmethod
    def _data(society: Society) -> dict:
        return map_rows([{field: getattr(society, field) for field in SOCIETY_COLUMNS}], SOCIETY_COLUMNS)[0]

    @staticmethod
    def _settings(society: Society) -> dict:
        values = effective_settings(society.organization.settings, society.settings)
        return {**values, "updatedAt": society.updated_at}

    @staticmethod
    def _audit_scope(society: Society) -> dict:
        return {"organization_id": society.organization_id, "society_id": society.pk}

    def _audit(self, action: str, society: Society, actor, **values) -> None:
        record_audit(action=action, entity=society, actor=actor, **self._audit_scope(society), **values)
