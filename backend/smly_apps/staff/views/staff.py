from django.db import transaction
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly_apps.accounts.notices import tell_added
from smly_apps.accounts.provisioning import find_or_create_user
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.views.common import apply_changes
from smly_apps.organizations.dates import past_date
from smly_apps.staff.dataclasses.request import CreateStaffRequest
from smly_apps.staff.employment import hire, leave, sync_staff_role
from smly_apps.staff.models import Staff
from smly_apps.units.views.common import lock_society

ROLE_NAMES = {Staff.Type.GUARD: "a guard"}
STAFF_COLUMNS = {
    "id": "staffId",
    "user_id": "userId",
    "name": "name",
    "phone": "phone",
    "staff_type": "staffType",
    "society_id": "societyId",
    "joined_on": "joinedOn",
    "left_on": "leftOn",
}


class StaffView:
    data_get = "Data fetched successfully"
    data_create = "Staff member added successfully"
    data_update = "Staff member updated successfully"
    data_delete = "Staff member removed successfully"

    @staticmethod
    def base(scope: TenantScope):
        return Staff.objects.for_scope(scope)

    def get_all_extract(self, params: GetAll, scope: TenantScope, society_id: int | None = None) -> Response:
        queryset = self.base(scope)
        if society_id:
            self._require_society(scope, society_id)
            queryset = queryset.filter(society_id=society_id)
        queryset = apply_list_params(queryset.order_by("name", "pk"), params, search_fields=("name", "phone"))
        rows, meta = paginate(queryset.values(*STAFF_COLUMNS), params)
        data = map_rows(rows, STAFF_COLUMNS, params.values)
        return success_response(self.data_get, {"data": data, **meta})

    def get_extract(self, scope: TenantScope, staff_id: int) -> Response:
        return success_response(self.data_get, self._data(self._find(scope, staff_id)))

    def create_extract(
        self, params: CreateStaffRequest, scope: TenantScope, actor, society_id: int | None = None
    ) -> Response:
        with transaction.atomic():
            society = lock_society(scope, society_id or params.society_id)
            # The phone is their sign-in. Without one the admin records their work.
            user = find_or_create_user(params.phone, params.name) if params.phone else None
            staff = hire(
                society, actor,
                user=user, name=params.name, phone=params.phone, staff_type=params.staff_type,
                joined_on=past_date(society, params.joined_on, "joined_on"),
            )
        if params.phone:
            tell_added(params.phone, society, ROLE_NAMES.get(params.staff_type, "a member of staff"))
        return success_response(self.data_create, self._data(staff), status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, staff_id: int) -> Response:
        with transaction.atomic():
            staff = self._locked(scope, staff_id)
            self._check_changes(staff, changes)
            apply_changes(
                staff, changes, actor, "staff_updated",
                organization_id=staff.organization_id, society_id=staff.society_id,
            )
            added = staff.user_id is None and bool(staff.phone) and staff.left_on is None
            if added:
                staff.user = find_or_create_user(staff.phone, staff.name)
                staff.save(update_fields=["user", "updated_at"])
                sync_staff_role(staff)
        if added:
            tell_added(staff.phone, staff.society, ROLE_NAMES.get(staff.staff_type, "a member of staff"))
        return success_response(self.data_update, self._data(staff))

    def delete_extract(self, scope: TenantScope, actor, staff_id: int) -> Response:
        with transaction.atomic():
            staff = self._locked(scope, staff_id)
            if staff.left_on is None:
                leave(staff, past_date(staff.society, None), actor)
        return success_response(self.data_delete)

    @staticmethod
    def _check_changes(staff: Staff, changes: dict) -> None:
        """Guards and other staff sign in differently, so changing between them is a new record."""
        is_guard = staff.staff_type == Staff.Type.GUARD
        new_type = changes.get("staff_type", staff.staff_type)
        if (new_type == Staff.Type.GUARD) != is_guard:
            raise ValidationError({"staff_type": "Remove this person and add them again"})
        if (is_guard or staff.user_id) and changes.get("phone", staff.phone) != staff.phone:
            raise ValidationError({"phone": "A sign-in phone cannot be changed; remove and add them again"})
        if "joined_on" in changes:
            past_date(staff.society, changes["joined_on"], "joined_on")
            if staff.left_on and changes["joined_on"] > staff.left_on:
                raise ValidationError({"joined_on": "This is after the date they left"})

    @staticmethod
    def _require_society(scope: TenantScope, society_id: int) -> None:
        if society_id not in scope.society_ids:
            raise Http404

    def _find(self, scope: TenantScope, staff_id: int) -> Staff:
        staff = self.base(scope).filter(pk=staff_id).first()
        if staff is None:
            raise Http404
        return staff

    def _locked(self, scope: TenantScope, staff_id: int) -> Staff:
        lock_society(scope, self._find(scope, staff_id).society_id)
        return self._find(scope, staff_id)

    @staticmethod
    def _data(staff: Staff) -> dict:
        return map_rows(list(Staff.objects.filter(pk=staff.pk).values(*STAFF_COLUMNS)), STAFF_COLUMNS)[0]
