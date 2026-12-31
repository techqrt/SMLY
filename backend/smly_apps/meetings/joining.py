"""Someone who becomes a resident is asked to the coming meetings that are for all residents."""
from django.utils import timezone

from smly_apps.meetings.models import Meeting, MeetingInvitee
from smly_apps.meetings.notices import tell


def join_upcoming(resident) -> None:
    """Call inside the transaction that holds the society lock."""
    coming = Meeting.objects.filter(
        society_id=resident.society_id, all_residents=True, cancelled_at__isnull=True,
        minutes_published_at__isnull=True, starts_at__gt=timezone.now(),
    ).select_related("society__organization")
    for meeting in coming:
        _, added = MeetingInvitee.objects.get_or_create(
            meeting=meeting, resident=resident,
            defaults={"society_id": meeting.society_id, "organization_id": meeting.organization_id},
        )
        if added:
            tell(meeting, "invited", "Meeting", [resident.pk])
