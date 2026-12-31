"""Accounts, seen by staff. One account serves every society, so changes here show in all of them."""
from django.db import transaction
from django.db.models import Case, CharField, F, OuterRef, Q, QuerySet, Subquery, Value, When
from django.db.models.functions import Coalesce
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
from smly_apps.complaints.release import release as release_complaints
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.names import known_as
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.dates import past_date
from smly_apps.organizations.models import Society
from smly_apps.residents.models import Occupancy, Resident
from smly_apps.service_providers.models import ServiceProvider
from smly_apps.service_providers.views.providers import end_provider
from smly_apps.staff.employment import leave
from smly_apps.staff.models import Staff

USER_COLUMNS = {
    "id": "userId",
    "shown_name": "name",
    "shown_phone": "phone",
    "shown_email": "email",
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


def shown(users: QuerySet, scope: TenantScope) -> QuerySet:
    """RWP sees the account. A society sees what it typed itself, where it typed anything."""
    if _is_rwp(scope):
        return users.annotate(shown_name=F("name"), shown_phone=F("phone"), shown_email=F("email"))
    mine = {"society_id__in": scope.society_ids}
    typed = (
        (Occupancy.objects.filter(resident__user=OuterRef("pk"), **mine), "entered_name", "entered_contact"),
        (Staff.objects.filter(user=OuterRef("pk"), **mine).exclude(phone=""), "name", "phone"),
        (ServiceProvider.objects.filter(user=OuterRef("pk"), **mine), "contact_person", "phone"),
    )
    text = CharField()
    names = [Subquery(rows.order_by("-pk").values(name)[:1]) for rows, name, _ in typed]
    contacts = [Subquery(rows.order_by("-pk").values(contact)[:1]) for rows, _, contact in typed]
    nothing = Value(None, output_field=text)
    return users.annotate(
        shown_name=Coalesce(*names, F("name"), output_field=text),
        contact=Coalesce(*contacts, output_field=text),
    ).annotate(
        shown_phone=Case(
            When(contact__isnull=True, then=F("phone")), When(contact__contains="@", then=nothing),
            default=F("contact"), output_field=text,
        ),
        shown_email=Case(
            When(contact__isnull=True, then=F("email")), When(contact__contains="@", then=F("contact")),
            default=nothing, output_field=text,
        ),
    )


class UsersView:
    data_get = "Data fetched successfully"
    data_create = "User created successfully"
    data_update = "User updated successfully"
    data_delete = "User deactivated successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope) -> Response:
        queryset = apply_list_params(
            shown(reachable_users(scope), scope).order_by("shown_name", "pk"),
            params,
            search_fields=("shown_name", "shown_phone", "shown_email"),
        )
        rows, meta = paginate(queryset.values(*USER_COLUMNS), params)
        data = map_rows(rows, USER_COLUMNS, params.values)
        return success_response(self.data_get, {"data": data, **meta})

    def get_extract(self, scope: TenantScope, user_id: int) -> Response:
        return success_response(self.data_get, self._data(self._find(scope, user_id), scope))

    def create_extract(self, params: CreateUserRequest, scope: TenantScope, actor) -> Response:
        with transaction.atomic():
            if User.get_by_identifier(params.identifier):
                raise Conflict(Constants.account_exists)
            field = "email" if "@" in params.identifier else "phone"
            user = User.objects.create_user(name=params.name, **{field: params.identifier})
            record_audit(action="user_created", entity=user, actor=actor, **self._audit_scope(scope))
        return success_response(self.data_create, self._data(user, scope), status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, user_id: int) -> Response:
        changes = dict(changes)
        confirmed = changes.pop("confirm", False)
        manages = bool(scope.organization_ids_allowing(Perm.user_manage))
        with transaction.atomic():
            if changes.get("is_active") is False:
                self._lock_societies(user_id)
            user = self._find(scope, user_id, lock=True)
            if "is_active" in changes and not manages:
                raise PermissionDenied(Constants.forbidden)
            if not _is_rwp(scope) and (self._is_rwp_account(user) or self._belongs_elsewhere(user, scope)):
                raise PermissionDenied(Constants.forbidden)
            # Taken first: a deactivation ends the links and a rename replaces the typed names.
            known = self._known_in(user, scope)
            if changes.get("is_active") is False:
                self._deactivate(user, actor, confirmed)
            if "name" in changes:
                self._rename_records(user, changes["name"], scope)
            self._apply(user, changes, actor, "user_updated", scope, known)
        return success_response(self.data_update, self._data(user, scope))

    def delete_extract(self, confirmed: bool, scope: TenantScope, actor, user_id: int) -> Response:
        with transaction.atomic():
            self._lock_societies(user_id)
            user = self._find(scope, user_id, lock=True)
            known = self._known_in(user, scope)
            self._deactivate(user, actor, confirmed)
            self._apply(user, {"is_active": False}, actor, "user_deactivated", scope, known)
        return success_response(self.data_delete)

    @staticmethod
    def _known_in(user: User, scope: TenantScope) -> dict:
        """{society id: the name it shows} for the caller's societies the person belongs to."""
        linked = set()
        for links in _links(user=user):
            linked.update(links.filter(society_id__in=scope.society_ids).values_list("society_id", flat=True))
        return {society_id: known_as(society_id, [user.pk])[user.pk][0] for society_id in sorted(linked)}

    def _apply(self, user: User, changes: dict, actor, action: str, scope: TenantScope, known: dict) -> None:
        """Saves, and records it in each society's log with only that society's old name."""
        old = {field: getattr(user, field) for field, value in changes.items() if getattr(user, field) != value}
        if old:
            for field in old:
                setattr(user, field, changes[field])
            user.save(update_fields=[*old, "updated_at"])
        where = self._audit_scope(scope)
        for society_id, name in known.items() or [(where["society_id"], None)]:
            before = dict(old)
            if "name" in changes and name is not None:
                before.pop("name", None)
                if name != changes["name"]:
                    before["name"] = name
            if before:
                record_audit(
                    action, user, actor, organization_id=where["organization_id"], society_id=society_id,
                    old_values=before, new_values={field: changes[field] for field in before},
                )

    @staticmethod
    def _lock_societies(user_id: int) -> None:
        """Before the account's row: whoever holds a society's lock may be linking this account."""
        linked = set()
        for model in (Staff, ServiceProvider, Membership):
            linked.update(model.objects.filter(user_id=user_id, society__isnull=False).values_list("society_id", flat=True))
        list(Society.objects.select_for_update(no_key=True).filter(pk__in=linked).order_by("pk"))

    def _deactivate(self, user: User, actor, confirmed: bool) -> None:
        """Ends the sign-ins, and with them the work the account was relied on for."""
        if user.pk == actor.pk:
            raise ValidationError("You cannot deactivate your own account")
        if user.is_active:
            employed = list(Staff.objects.filter(user=user, left_on__isnull=True).select_related("society__organization"))
            providing = list(ServiceProvider.objects.filter(user=user, is_active=True).select_related("society"))
            alone = self._only_admin_of(user)
            held = [
                *(f"staff of {row.society.name}" for row in employed),
                *(f"a service provider of {row.society.name}" for row in providing),
                *(f"the only admin of {name}" for name in alone),
            ]
            if held and not confirmed:
                raise Conflict(f"This account is {', '.join(held)}. Send confirm=true to deactivate it anyway")
            for row in employed:
                leave(row, past_date(row.society, None), actor)
            for row in providing:
                end_provider(row, actor)
            release_complaints(actor, assigned_user_id=user.pk)
        UserSession.revoke(UserSession.objects.filter(user=user))

    @staticmethod
    def _only_admin_of(user: User) -> list:
        admins = Membership.objects.filter(role__code=Roles.society_admin, is_active=True, society__is_active=True)
        others = admins.filter(user__is_active=True).exclude(user=user).values("society_id")
        return list(admins.filter(user=user).exclude(society_id__in=others).values_list("society__name", flat=True))

    @staticmethod
    def _rename_records(user: User, name: str, scope: TenantScope) -> None:
        """A correction must show where the society's own typed name is shown."""
        mine = {"society_id__in": scope.society_ids}
        Occupancy.objects.filter(resident__user=user, **mine).update(entered_name=name)
        Staff.objects.filter(user=user, **mine).update(name=name)
        ServiceProvider.objects.filter(user=user, **mine).update(contact_person=name)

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
    def _data(user: User, scope: TenantScope) -> dict:
        rows = shown(User.objects.filter(pk=user.pk), scope).values(*USER_COLUMNS)
        return map_rows(list(rows), USER_COLUMNS)[0]
