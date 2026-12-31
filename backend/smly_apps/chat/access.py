"""Who is in a society's room: those who currently live in or own a flat there, and its admins."""
from django.http import Http404

from smly_apps.access.permission_registry import Perm
from smly_apps.common.exceptions import Conflict
from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.models import Society
from smly_apps.organizations.settings_registry import effective_settings
from smly_apps.residents.access import current_occupancies

OFF = "The society's chat is switched off"


def moderated(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.chat_moderate,)).society_ids


def member_societies(scope: TenantScope, user) -> set:
    lived = current_occupancies(user, scope.society_ids).filter(resident__is_active=True)
    return set(moderated(scope)) | set(lived.values_list("society_id", flat=True))


def is_on(society: Society) -> bool:
    return effective_settings(society.organization.settings, society.settings)["common_chat"]


def open_societies(scope: TenantScope, user) -> set:
    found = Society.objects.filter(pk__in=member_societies(scope, user)).select_related("organization")
    return {society.pk for society in found if is_on(society)}


def room(scope: TenantScope, user, society_id: int, moderating: bool = False) -> Society:
    """The society, when the caller is in its room and the room is on. With `moderating`, its
    admins may also look while it is off."""
    if society_id not in member_societies(scope, user):
        raise Http404
    society = Society.objects.select_related("organization").get(pk=society_id)
    if not is_on(society) and not (moderating and society_id in moderated(scope)):
        raise Conflict(OFF)
    return society
