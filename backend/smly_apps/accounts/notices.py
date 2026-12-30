"""Messages to a number or email that someone else typed in."""
from datetime import timedelta

from django.utils import timezone
from rest_framework.exceptions import Throttled

from smly.constants import Constants
from smly_apps.accounts.sender import deliver
from smly_apps.audit.models import AuditLog

# What one resident may cause to be sent in a day: invitations and direct family additions.
RESIDENT_MESSAGES_PER_DAY = 10
COUNTED = ("invitation_sent", "invitation_resent", "added_notice_sent")


def require_allowance(actor) -> None:
    """For residents. Call with the society locked, before recording the action."""
    since = timezone.now() - timedelta(days=1)
    if AuditLog.objects.filter(actor=actor, action__in=COUNTED, created_at__gt=since).count() >= RESIDENT_MESSAGES_PER_DAY:
        raise Throttled(detail=Constants.invitation_wait)


def tell_added(identifier: str, society, role: str) -> None:
    """So a mistyped number learns of the access it was given. Call after commit."""
    what = "email" if "@" in identifier else "phone number"
    deliver(
        identifier,
        f"You have been added to {society.name} on SMLY as {role}. Sign in with this {what}. "
        "If you did not expect this, do not sign in and ignore this.",
    )
