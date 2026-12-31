from django.db import transaction
from django.db.models import Q, QuerySet
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly.constants import Constants, Roles
from smly_apps.access.dataclasses.request import CreateRoleRequest, SetPermissionsRequest
from smly_apps.access.models import Membership, Permission, Role, RolePermission
from smly_apps.access.permission_registry import Perm
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.views.common import check_version

ROLE_COLUMNS = {
    "id": "roleId",
    "code": "code",
    "name": "name",
    "description": "description",
    "level": "level",
    "is_system": "isSystem",
    "is_active": "isActive",
    "updated_at": "updatedAt",
}


class RoleView:
    data_get = "Data fetched successfully"
    data_create = "Role created successfully"
    data_update = "Role updated successfully"
    data_delete = "Role deactivated successfully"
    data_permissions = "Permissions updated successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope) -> Response:
        queryset = apply_list_params(self._visible(scope).order_by("pk"), params, search_fields=("code", "name"))
        rows, meta = paginate(queryset.values(*ROLE_COLUMNS), params)
        data = self._with_permissions(rows, params.values)
        return success_response(self.data_get, {"data": data, **meta})

    def get_extract(self, scope: TenantScope, role_id: int) -> Response:
        return success_response(self.data_get, self._data(self._find(scope, role_id)))

    def create_extract(self, params: CreateRoleRequest, scope: TenantScope, actor) -> Response:
        # Custom roles are society roles only, so none can ever hold organization-wide powers.
        organization_id = min(scope.organization_ids_allowing(Perm.role_manage))
        with transaction.atomic():
            role = Role.objects.create(
                code=params.code,
                name=params.name,
                description=params.description,
                level=Role.Level.SOCIETY,
                organization_id=organization_id,
            )
            self._audit("role_created", role, actor, scope, new_values={"code": role.code, "name": role.name})
        return success_response(self.data_create, self._data(role), status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, role_id: int) -> Response:
        with transaction.atomic():
            role = self._find(scope, role_id, lock=True)
            check_version(role, changes)
            self._apply(role, changes, scope, actor, "role_updated")
        return success_response(self.data_update, self._data(role))

    def delete_extract(self, scope: TenantScope, actor, role_id: int) -> Response:
        with transaction.atomic():
            role = self._find(scope, role_id, lock=True)
            self._apply(role, {"is_active": False}, scope, actor, "role_deactivated")
        return success_response(self.data_delete)

    def set_permissions_extract(
        self, params: SetPermissionsRequest, scope: TenantScope, actor, role_id: int
    ) -> Response:
        codes = params.codes
        with transaction.atomic():
            role = self._find(scope, role_id, lock=True)
            permissions = self._grantable(role, codes)
            check_version(role, {"updated_at": params.updated_at})
            old = self._codes([role.pk]).get(role.pk, [])
            removed = set(old) - set(codes)
            # One shared role: what it loses, the admins of every society lose.
            if removed and role.code == Roles.society_admin and not params.confirm:
                raise Conflict(
                    f"This removes {len(removed)} permissions from the admins of every society. "
                    "Send confirm=true to do it anyway"
                )
            if set(old) != set(codes):
                RolePermission.objects.filter(role=role).delete()
                RolePermission.objects.bulk_create(
                    [RolePermission(role=role, permission=permission) for permission in permissions]
                )
                role.save(update_fields=["updated_at"])
                self._audit(
                    "role_permissions_changed", role, actor, scope,
                    old_values={"permissions": old}, new_values={"permissions": codes},
                )
        return success_response(self.data_permissions, self._data(role))

    def _apply(self, role: Role, changes: dict, scope: TenantScope, actor, action: str) -> None:
        if role.organization_id is None:
            raise ValidationError(Constants.role_built_in)
        old = {field: getattr(role, field) for field, value in changes.items() if getattr(role, field) != value}
        if not old:
            return
        if changes.get("is_active") is False and Membership.objects.filter(role=role, is_active=True).exists():
            raise Conflict(Constants.role_in_use)
        for field in old:
            setattr(role, field, changes[field])
        role.save(update_fields=[*old, "updated_at"])
        new = {field: changes[field] for field in old}
        self._audit(action, role, actor, scope, old_values=old, new_values=new)

    @staticmethod
    def _grantable(role: Role, codes: list) -> list:
        if role.code == Roles.rwp_super_admin:
            raise ValidationError("The RWP super admin always holds every permission")
        if role.organization_id is None and role.code != Roles.society_admin:
            raise ValidationError(Constants.role_fixed_permissions)
        permissions = list(Permission.objects.filter(code__in=codes))
        unknown = sorted(set(codes) - {permission.code for permission in permissions})
        if unknown:
            raise ValidationError({"permissions": f"Unknown permissions: {', '.join(unknown)}"})
        too_wide = sorted(permission.code for permission in permissions if permission.level != role.level)
        if too_wide:
            raise ValidationError({"permissions": f"Not for a {role.level} role: {', '.join(too_wide)}"})
        return permissions

    @staticmethod
    def _visible(scope: TenantScope) -> QuerySet:
        return Role.objects.filter(Q(organization__isnull=True) | Q(organization_id__in=scope.organization_ids))

    def _find(self, scope: TenantScope, role_id: int, lock: bool = False) -> Role:
        queryset = self._visible(scope)
        if lock:
            queryset = queryset.select_for_update()
        role = queryset.filter(pk=role_id).first()
        if role is None:
            raise Http404
        return role

    def _data(self, role: Role) -> dict:
        return self._with_permissions([{field: getattr(role, field) for field in ROLE_COLUMNS}])[0]

    def _with_permissions(self, rows: list, values: str = "") -> list:
        codes = self._codes([row["id"] for row in rows])
        data = map_rows(rows, ROLE_COLUMNS, values)
        for item, row in zip(data, rows):
            if not values:
                holds_all = row["code"] == Roles.rwp_super_admin
                item["permissions"] = (
                    list(Permission.objects.values_list("code", flat=True)) if holds_all else codes.get(row["id"], [])
                )
        return data

    @staticmethod
    def _codes(role_ids: list) -> dict:
        codes: dict = {}
        rows = RolePermission.objects.filter(role_id__in=role_ids).order_by("permission__code")
        for role_id, code in rows.values_list("role_id", "permission__code"):
            codes.setdefault(role_id, []).append(code)
        return codes

    @staticmethod
    def _audit(action: str, role: Role, actor, scope: TenantScope, **values) -> None:
        organization_id = role.organization_id or min(scope.organization_ids)
        record_audit(action=action, entity=role, actor=actor, organization_id=organization_id, **values)
