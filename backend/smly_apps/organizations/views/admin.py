from django.db import transaction
from django.db.models import Q, QuerySet
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly.constants import Constants, Roles
from smly_apps.access.models import Membership, Role
from smly_apps.accounts.models import User
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.dataclasses.request import CreateAdminRequest
from smly_apps.organizations.models import Society
from smly_apps.organizations.views.common import apply_changes

ADMIN_COLUMNS = {
    "id": "adminId",
    "user_id": "userId",
    "user__name": "name",
    "user__phone": "phone",
    "user__email": "email",
    "society_id": "societyId",
    "society__name": "societyName",
    "role_id": "roleId",
    "role__code": "role",
    "is_active": "isActive",
    "created_at": "createdAt",
}


class AdminView:
    data_get = "Data fetched successfully"
    data_create = "Society admin assigned successfully"
    data_update = "Society admin updated successfully"
    data_delete = "Society admin removed successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope) -> Response:
        queryset = apply_list_params(
            self._admins(scope).order_by("pk"), params, search_fields=("user__name", "user__phone", "user__email")
        )
        rows, meta = paginate(queryset.values(*ADMIN_COLUMNS), params)
        data = map_rows(rows, ADMIN_COLUMNS, params.values)
        return success_response(self.data_get, {"data": data, **meta})

    def get_extract(self, scope: TenantScope, admin_id: int) -> Response:
        return success_response(self.data_get, self._data(scope, admin_id))

    def create_extract(self, params: CreateAdminRequest, scope: TenantScope, actor) -> Response:
        society = Society.objects.filter(pk=params.society_id, organization_id__in=scope.organization_ids).first()
        if society is None:
            raise Http404
        self._require_active_society(society)
        with transaction.atomic():
            role = self._assignable_role(params.role_id, society.organization_id)
            user = self._find_or_create_user(params)
            membership = self._assign(user, society, role, actor)
        return success_response(self.data_create, self._data(scope, membership.pk), status.HTTP_201_CREATED)

    def status_extract(self, is_active: bool, scope: TenantScope, actor, admin_id: int) -> Response:
        with transaction.atomic():
            membership = self._admins(scope).select_for_update(of=("self",)).filter(pk=admin_id).first()
            if membership is None:
                raise Http404
            if is_active:
                self._require_active_society(membership.society)
                self._require_active_user(membership.user)
                self._assignable_role(membership.role_id, membership.organization_id)
            action = "society_admin_reactivated" if is_active else "society_admin_removed"
            apply_changes(
                membership, {"is_active": is_active}, actor, action,
                organization_id=membership.organization_id, society_id=membership.society_id,
            )
        if not is_active:
            return success_response(self.data_delete)
        return success_response(self.data_update, self._data(scope, admin_id))

    @staticmethod
    def _admins(scope: TenantScope) -> QuerySet:
        # The built-in society admin role and every custom role.
        return Membership.objects.filter(
            Q(role__code=Roles.society_admin) | Q(role__organization__isnull=False),
            organization_id__in=scope.organization_ids,
        )

    def _data(self, scope: TenantScope, admin_id: int) -> dict:
        row = self._admins(scope).filter(pk=admin_id).values(*ADMIN_COLUMNS).first()
        if row is None:
            raise Http404
        return map_rows([row], ADMIN_COLUMNS)[0]

    def _find_or_create_user(self, params: CreateAdminRequest) -> User:
        user = User.get_by_identifier(params.identifier)
        if user is None:
            # No password: they sign in by OTP, or set one through forgot-password.
            field = "email" if "@" in params.identifier else "phone"
            return User.objects.create_user(name=params.name, **{field: params.identifier})
        self._require_active_user(user)
        return user

    @staticmethod
    def _assignable_role(role_id: int | None, organization_id: int) -> Role:
        """Locks the role, so it cannot be deactivated while it is being given out."""
        allowed = Role.objects.select_for_update().filter(
            Q(code=Roles.society_admin) | Q(organization_id=organization_id), is_active=True
        )
        role = allowed.filter(pk=role_id).first() if role_id else allowed.filter(code=Roles.society_admin).first()
        if role is None:
            raise ValidationError({"role_id": "This role cannot be assigned"})
        return role

    @staticmethod
    def _assign(user: User, society: Society, role: Role, actor) -> Membership:
        existing = Membership.objects.filter(user=user, society=society, role=role).order_by("-is_active", "-pk").first()
        if existing and existing.is_active:
            raise Conflict(Constants.role_already_held)
        membership = existing or Membership(
            user=user, organization_id=society.organization_id, society=society, role=role
        )
        membership.is_active = True
        membership.save()
        record_audit(
            action="society_admin_assigned",
            entity=membership,
            actor=actor,
            organization_id=society.organization_id,
            society_id=society.pk,
            new_values={"user_id": user.pk, "role": role.code},
        )
        return membership

    @staticmethod
    def _require_active_society(society: Society) -> None:
        if not society.is_active:
            raise ValidationError({"society_id": "This society is deactivated"})

    @staticmethod
    def _require_active_user(user: User) -> None:
        if not user.is_active:
            raise ValidationError("This user is deactivated")
