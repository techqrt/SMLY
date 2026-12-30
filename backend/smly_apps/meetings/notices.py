"""What invited people are told. Call inside the transaction."""
from smly_apps.meetings.models import Meeting
from smly_apps.notifications.events import publish
from smly_apps.organizations.dates import zone_of
from smly_apps.residents.models import Occupancy


def people(meeting: Meeting, resident_ids=None) -> list:
    """Accounts of the invited who still have a flat in the society."""
    invited = meeting.invitees.values("resident_id") if resident_ids is None else resident_ids
    current = Occupancy.objects.filter(
        society_id=meeting.society_id, resident_id__in=invited, end_date__isnull=True,
        resident__is_active=True, resident__user__isnull=False,
    )
    return sorted(set(current.values_list("resident__user_id", flat=True)))


def tell(meeting: Meeting, what: str, headline: str, resident_ids=None, **options) -> None:
    """Queued for the sweep, so a large society is not one call per person. No agenda in the text:
    a phone shows it on a locked screen."""
    when = meeting.starts_at.astimezone(zone_of(meeting.society))
    publish(
        f"meeting_{what}", {"meetingId": meeting.pk, "societyId": meeting.society_id}, [],
        users=people(meeting, resident_ids), title=f"{headline}: {meeting.title}"[:150],
        body=f"{when:%d %b %Y, %H:%M} at {meeting.place}"[:300], queue=False, **options,
    )
