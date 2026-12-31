from django.db import transaction
from django.http import Http404
from rest_framework import status

from smly_apps.access.permission_registry import Perm
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.directory.access import managed_societies, readable_societies
from smly_apps.directory.models import EmergencyContact
from smly_apps.organizations.views.common import apply_changes
from smly_apps.service_providers.models import ProviderService, ServiceProvider
from smly_apps.staff.models import Staff
from smly_apps.units.views.common import lock_society

COLUMNS = {
    "id": "contactId",
    "society_id": "societyId",
    "name": "name",
    "kind": "kind",
    "phone": "phone",
    "notes": "notes",
    "is_active": "isActive",
}
STAFF_COLUMNS = {"name": "name", "staff_type": "staffType", "phone": "phone"}
PROVIDER_COLUMNS = {"id": "providerId", "business_name": "businessName", "phone": "phone"}


class DirectoryView:
    data_get = "Data fetched successfully"

    def get_extract(self, scope: TenantScope, user, society_id: int):
        if society_id not in readable_societies(scope, user):
            raise Http404
        contacts = EmergencyContact.objects.filter(society_id=society_id, is_active=True)
        staff = Staff.objects.filter(society_id=society_id, left_on__isnull=True)
        providers = list(
            ServiceProvider.objects.filter(society_id=society_id, is_active=True)
            .order_by("business_name", "pk").values(*PROVIDER_COLUMNS)
        )
        services: dict = {}
        offered = ProviderService.objects.filter(society_id=society_id, is_active=True).order_by("name", "pk")
        for provider_id, name in offered.values_list("provider_id", "name"):
            services.setdefault(provider_id, []).append(name)
        listed = map_rows(providers, PROVIDER_COLUMNS)
        for row, data in zip(providers, listed):
            data["services"] = services.get(row["id"], [])
        return success_response(self.data_get, {
            "emergencyContacts": map_rows(list(contacts.order_by("kind", "name", "pk").values(*COLUMNS)), COLUMNS),
            "staff": map_rows(list(staff.order_by("name", "pk").values(*STAFF_COLUMNS)), STAFF_COLUMNS),
            "providers": listed,
        })


def _require_new(row: EmergencyContact) -> None:
    """The same name and number twice is a repeated press, not a second contact."""
    same = EmergencyContact.objects.filter(
        society_id=row.society_id, name__iexact=row.name, phone=row.phone, is_active=True
    ).exclude(pk=row.pk)
    if row.is_active and same.exists():
        raise Conflict("This contact is already listed")


class ContactView:
    data_get = "Data fetched successfully"
    data_create = "Contact added successfully"
    data_update = "Contact updated successfully"
    data_delete = "Contact removed successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope, user):
        managed = managed_societies(scope)
        rows = EmergencyContact.objects.filter(society_id__in=readable_societies(scope, user))
        visible = rows.filter(is_active=True) | rows.filter(society_id__in=managed)
        queryset = apply_list_params(visible.order_by("name", "pk"), params, search_fields=("name", "phone"))
        found, meta = paginate(queryset.values(*COLUMNS), params)
        return success_response(self.data_get, {"data": map_rows(found, COLUMNS, params.values), **meta})

    def create_extract(self, params: dict, scope: TenantScope, actor):
        allowed = scope.restrict_to_permissions((Perm.directory_manage,))
        values = dict(params)
        society_id = values.pop("society_id")
        with transaction.atomic():
            society = lock_society(allowed, society_id)
            _require_new(EmergencyContact(society=society, **values))
            row = EmergencyContact.objects.create(society=society, **values)
            record_audit(
                action="emergency_contact_added", entity=row, actor=actor,
                new_values={"name": row.name, "phone": row.phone},
                organization_id=row.organization_id, society_id=row.society_id,
            )
        return success_response(self.data_create, self._data(row), status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, contact_id: int, message: str = ""):
        with transaction.atomic():
            row = (
                EmergencyContact.objects.select_for_update(no_key=True)
                .filter(society_id__in=managed_societies(scope), pk=contact_id).first()
            )
            if row is None:
                raise Http404
            if {"name", "phone", "is_active"} & set(changes):
                after = {n: changes.get(n, getattr(row, n)) for n in ("name", "phone", "is_active")}
                _require_new(EmergencyContact(pk=row.pk, society_id=row.society_id, **after))
            apply_changes(
                row, changes, actor, "emergency_contact_updated",
                organization_id=row.organization_id, society_id=row.society_id,
            )
        return success_response(message or self.data_update, self._data(row))

    @staticmethod
    def _data(row: EmergencyContact) -> dict:
        return map_rows(list(EmergencyContact.objects.filter(pk=row.pk).values(*COLUMNS)), COLUMNS)[0]
