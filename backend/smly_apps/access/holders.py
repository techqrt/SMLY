from smly_apps.access.models import Membership, RolePermission


def holders_of(society_id: int, permission: str) -> list:
    """Accounts that hold the permission through a role in the society itself."""
    roles = RolePermission.objects.filter(permission__code=permission).values("role_id")
    return list(
        Membership.objects.filter(
            society_id=society_id, role_id__in=roles, is_active=True, user__is_active=True
        ).values_list("user_id", flat=True)
    )
