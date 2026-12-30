"""A meeting is seen by those invited, while they still live in or own there, and by those who run it."""
from django.db.models import Q, QuerySet

from smly_apps.access.permission_registry import Perm
from smly_apps.common.tenancy import TenantScope
from smly_apps.meetings.models import Meeting, MeetingInvitee
from smly_apps.residents.access import current_occupancies


def managed(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.meeting_manage,)).society_ids


def visible_meetings(scope: TenantScope, user) -> QuerySet:
    current = current_occupancies(user, scope.society_ids).values("resident_id")
    invited = MeetingInvitee.objects.filter(resident_id__in=current).values("meeting_id")
    return Meeting.objects.filter(Q(society_id__in=managed(scope)) | Q(pk__in=invited))
