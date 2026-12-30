"""A request or an approval is good for twelve hours, unless the person or goods have already moved."""
import datetime as dt

from django.db.models import Q
from django.utils import timezone

from smly.constants import Constants
from smly_apps.common.exceptions import Conflict

EXPIRES_AFTER = dt.timedelta(hours=12)
OPEN = ("pending", "approved")


def since() -> dt.datetime:
    """Anything registered before this has lapsed."""
    return timezone.now() - EXPIRES_AFTER


def lapsed(created_at: dt.datetime) -> bool:
    return created_at < since()


def require_current(row) -> None:
    if lapsed(row.created_at):
        raise Conflict(Constants.request_expired)


def waiting() -> Q:
    """Visits that can still be answered."""
    return Q(status="pending", created_at__gte=since())
