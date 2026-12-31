"""Dates as they are where the society is, not where the server is."""
from datetime import date, datetime
from zoneinfo import ZoneInfo

from rest_framework.exceptions import ValidationError

from smly_apps.organizations.models import Society
from smly_apps.organizations.settings_registry import effective_settings


def zone_of(society: Society) -> ZoneInfo:
    return ZoneInfo(effective_settings(society.organization.settings, society.settings)["timezone"])


def local_time(value: datetime | None, society: Society) -> datetime | None:
    """A time sent without a zone is the society's wall clock."""
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=zone_of(society))


def today(society: Society) -> date:
    return datetime.now(zone_of(society)).date()


def past_date(society: Society, value: date | None, field: str = "start_date") -> date:
    """The given date, or today. The future is refused."""
    now = today(society)
    if value and value > now:
        raise ValidationError({field: "The date cannot be in the future"})
    return value or now
