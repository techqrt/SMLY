"""The service provider role follows the provider record. Call inside a transaction."""
from smly.constants import Roles
from smly_apps.access.models import Membership, Role
from smly_apps.service_providers.models import ServiceProvider


def sync_provider_role(provider: ServiceProvider) -> None:
    listed = ServiceProvider.objects.filter(
        society_id=provider.society_id, user_id=provider.user_id, is_active=True
    ).exists()
    role = Role.objects.get(code=Roles.service_provider)
    held = Membership.objects.filter(user_id=provider.user_id, society_id=provider.society_id, role=role)
    membership = held.order_by("-is_active", "-pk").first()
    if not listed:
        if membership and membership.is_active:
            membership.deactivate()
        return
    if membership is None:
        membership = Membership(
            user_id=provider.user_id, organization_id=provider.organization_id,
            society=provider.society, role=role,
        )
    membership.is_active = True
    membership.save()
