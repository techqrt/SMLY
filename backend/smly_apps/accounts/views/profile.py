from django.db import transaction
from rest_framework.response import Response

from smly_apps.access.models import Membership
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


class ProfileView:
    data_get = "Data fetched successfully"
    data_update = "Profile updated successfully"

    def get_extract(self, user: User) -> Response:
        return success_response(self.data_get, {**user_data(user), "memberships": membership_data(user)})

    def roles_extract(self, user: User) -> Response:
        return success_response(self.data_get, membership_data(user))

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
