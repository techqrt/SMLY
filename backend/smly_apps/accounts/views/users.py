"""Accounts, seen by staff. One account serves every society, so changes here show in all of them."""
from django.db import transaction
from django.db.models import Q, QuerySet
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from smly.constants import Constants, Roles
from smly_apps.access.models import Membership
from smly_apps.access.permission_registry import Perm
from smly_apps.accounts.dataclasses.request.users import CreateUserRequest
from smly_apps.accounts.models import User, UserSession
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.views.common import apply_changes
from smly_apps.residents.models import Resident
from smly_apps.staff.models import Staff

USER_COLUMNS = {
    "id": "userId",
    "name": "name",
    "phone": "phone",
    "email": "email",
    "is_active": "isActive",
    "created_at": "createdAt",
}


def _is_rwp(scope: TenantScope) -> bool:
    return any(grant.role == Roles.rwp_super_admin for grant in scope.grants)


def _links(**filters) -> tuple:
    """The three ways an account belongs to a society now: a role, residency or employment."""
    return (
        Membership.objects.filter(society__isnull=False, is_active=True, **filters),
        Resident.objects.filter(is_active=True, **filters),
        Staff.objects.filter(left_on__isnull=True, user__isnull=False, **filters),
    )


def reachable_users(scope: TenantScope) -> QuerySet:
    """RWP sees every account; others those linked to their societies now."""
    if _is_rwp(scope) and not scope.selected_society_id:
        return User.objects.all()
    roles, residents, staff = _links(society_id__in=scope.society_ids)
    return User.objects.filter(
        Q(pk__in=roles.values("user_id")) | Q(pk__in=residents.values("user_id")) | Q(pk__in=staff.values("user_id"))
    )


class UsersView:
    data_get = "Data fetched successfully"
    data_create = "User created successfully"
    data_update = "User updated successfully"
    data_delete = "User deactivated successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope) -> Response:
        queryset = apply_list_params(
            reachable_users(scope).order_by("name", "pk"), params, search_fields=("name", "phone", "email")
        )
        rows, meta = paginate(queryset.values(*USER_COLUMNS), params)
        data = map_rows(rows, USER_COLUMNS, params.values)
        return success_response(self.data_get, {"data": data, **meta})

    def get_extract(self, scope: TenantScope, user_id: int) -> Response:
        return success_response(self.data_get, self._data(self._find(scope, user_id)))

    def create_extract(self, params: CreateUserRequest, scope: TenantScope, actor) -> Response:
        with transaction.atomic():
            if User.get_by_identifier(params.identifier):
                raise Conflict(Constants.account_exists)
            field = "email" if "@" in params.identifier else "phone"
            user = User.objects.create_user(name=params.name, **{field: params.identifier})
            record_audit(action="user_created", entity=user, actor=actor, **self._audit_scope(scope))
        return success_response(self.data_create, self._data(user), status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, user_id: int) -> Response:
        manages = bool(scope.organization_ids_allowing(Perm.user_manage))
        with transaction.atomic():
            user = self._find(scope, user_id, lock=True)
            if "is_active" in changes and not manages:
                raise PermissionDenied(Constants.forbidden)
            if not _is_rwp(scope) and (self._is_rwp_account(user) or self._belongs_elsewhere(user, scope)):
                raise PermissionDenied(Constants.forbidden)
            if changes.get("is_active") is False:
                self._deactivate(user, actor)
            apply_changes(user, changes, actor, "user_updated", **self._audit_scope(scope))
        return success_response(self.data_update, self._data(user))

    def delete_extract(self, scope: TenantScope, actor, user_id: int) -> Response:
        with transaction.atomic():
            user = self._find(scope, user_id, lock=True)
            self._deactivate(user, actor)
            apply_changes(user, {"is_active": False}, actor, "user_deactivated", **self._audit_scope(scope))
        return success_response(self.data_delete)

    @staticmethod
    def _deactivate(user: User, actor) -> None:
        if user.pk == actor.pk:
            raise ValidationError("You cannot deactivate your own account")
        UserSession.revoke(UserSession.objects.filter(user=user))

    @staticmethod
    def _is_rwp_account(user: User) -> bool:
        if user.is_staff or user.is_superuser:
            return True
        return Membership.objects.filter(user=user, role__code=Roles.rwp_super_admin, is_active=True).exists()

    @staticmethod
    def _belongs_elsewhere(user: User, scope: TenantScope) -> bool:
        """One name serves every society, so only an account wholly in one's own may be renamed."""
        return any(
            links.exclude(society_id__in=scope.society_ids).exists() for links in _links(user=user)
        )

    @staticmethod
    def _find(scope: TenantScope, user_id: int, lock: bool = False) -> User:
        queryset = User.objects.select_for_update() if lock else User.objects
        user = queryset.filter(pk=user_id).first()
        if user is None or not reachable_users(scope).filter(pk=user_id).exists():
            raise Http404
        return user

    @staticmethod
    def _audit_scope(scope: TenantScope) -> dict:
        return {"organization_id": min(scope.organization_ids), "society_id": scope.selected_society_id}

    @staticmethod
    def _data(user: User) -> dict:
        return map_rows(list(User.objects.filter(pk=user.pk).values(*USER_COLUMNS)), USER_COLUMNS)[0]
