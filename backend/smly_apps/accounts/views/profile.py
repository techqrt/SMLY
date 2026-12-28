from django.db import transaction
from rest_framework.response import Response

from smly.constants import Roles
from smly_apps.access.models import Membership, RolePermission
from smly_apps.access.permission_registry import PERMISSIONS
from smly_apps.accounts.dataclasses.request.auth import UpdateProfileRequest
from smly_apps.accounts.models import User
from smly_apps.audit.writer import record_audit
from smly_apps.common.mapper import map_rows
from smly_apps.common.responses import success_response

MEMBERSHIP_COLUMNS = {
    "role__code": "role",
    "organization_id": "organizationId",
    "organization__name": "organizationName",
    "society_id": "societyId",
    "society__name": "societyName",
}


def user_data(user: User) -> dict:
    return {"userId": user.pk, "name": user.name, "phone": user.phone, "email": user.email}


def membership_data(user: User) -> list:
    return map_rows(list(Membership.in_force(user).values(*MEMBERSHIP_COLUMNS)), MEMBERSHIP_COLUMNS)


def permission_data(user: User) -> list:
    """What the user may do, one entry per society (and one for the organization)."""
    memberships = list(
        Membership.in_force(user).values("organization_id", "society_id", "role_id", "role__code")
    )
    granted: dict = {}
    for role_id, code in RolePermission.objects.filter(
        role_id__in=[row["role_id"] for row in memberships]
    ).values_list("role_id", "permission__code"):
        granted.setdefault(role_id, set()).add(code)

    places: dict = {}
    for row in memberships:
        codes = places.setdefault((row["organization_id"], row["society_id"]), set())
        codes.update(PERMISSIONS if row["role__code"] == Roles.rwp_super_admin else granted.get(row["role_id"], ()))
    return [
        {"organizationId": organization_id, "societyId": society_id, "permissions": sorted(codes)}
        for (organization_id, society_id), codes in places.items()
    ]


class ProfileView:
    data_get = "Data fetched successfully"
    data_update = "Profile updated successfully"

    def get_extract(self, user: User) -> Response:
        return success_response(self.data_get, {**user_data(user), "memberships": membership_data(user)})

    def roles_extract(self, user: User) -> Response:
        return success_response(self.data_get, membership_data(user))

    def permissions_extract(self, user: User) -> Response:
        return success_response(self.data_get, permission_data(user))

    def update_extract(self, params: UpdateProfileRequest, user: User) -> Response:
        with transaction.atomic():
            old_name = user.name
            user.name = params.name
            user.save(update_fields=["name", "updated_at"])
            record_audit(
                action="profile_updated",
                entity=user,
                actor=user,
                old_values={"name": old_name},
                new_values={"name": user.name},
            )
        return success_response(self.data_update, user_data(user))
