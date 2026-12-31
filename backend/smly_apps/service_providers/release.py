"""Cancels bookings that can no longer be carried out. Call inside a transaction."""
import datetime as dt

from django.db import transaction
from django.db.models import Q, QuerySet
from django.utils import timezone

from smly_apps.notifications.events import publish
from smly_apps.service_providers.models import ServiceBooking
from smly_apps.service_providers.views.common import audit

Status = ServiceBooking.Status
OPEN = (Status.REQUESTED, Status.ACCEPTED)
# How long a request without a preferred time waits for an answer.
ANSWER_WITHIN = dt.timedelta(days=7)

PROVIDER_GONE = "The provider is no longer listed"
MOVED_OUT = "No longer living in the flat"
NOT_ANSWERED = "Not answered in time"


def tell(event: str, booking: ServiceBooking, user_id: int, body: str) -> None:
    data = {"bookingId": booking.pk, "societyId": booking.society_id}
    publish(event, data, [], users=[user_id], title="Services", body=body)


def unanswered() -> Q:
    """Requests whose time has gone by."""
    now = timezone.now()
    return Q(status=Status.REQUESTED) & (
        Q(preferred_at__lt=now) | Q(preferred_at__isnull=True, created_at__lt=now - ANSWER_WITHIN)
    )


def lapsed(booking: ServiceBooking) -> bool:
    now = timezone.now()
    if booking.preferred_at:
        return booking.preferred_at < now
    return booking.created_at < now - ANSWER_WITHIN


def cancel_open(bookings: QuerySet, reason: str, actor, to_provider: bool = False) -> int:
    """Tells the other side: whoever booked, or the provider."""
    rows = list(
        bookings.filter(status__in=OPEN)
        .select_for_update(of=("self",), no_key=True)
        .select_related("provider", "service", "society")
    )
    for booking in rows:
        _cancel(booking, reason, actor, to_provider)
    return len(rows)


def _cancel(booking: ServiceBooking, reason: str, actor, to_provider: bool) -> None:
    booking.status, booking.decline_reason = Status.CANCELLED, reason
    booking.save()
    audit("booking_cancelled", booking, actor, {"status": booking.status, "reason": reason})
    user_id = booking.provider.user_id if to_provider else booking.booked_by_id
    tell("booking_cancelled", booking, user_id, f"The booking for {booking.service.name} was cancelled: {reason}")


def cancel_unanswered() -> int:
    count = 0
    for pk in list(ServiceBooking.objects.filter(unanswered()).values_list("pk", flat=True)):
        with transaction.atomic():
            booking = (
                ServiceBooking.objects.filter(unanswered(), pk=pk)
                .select_for_update(of=("self",), no_key=True, skip_locked=True)
                .select_related("provider", "service", "society")
                .first()
            )
            if booking:
                _cancel(booking, NOT_ANSWERED, None, to_provider=False)
                count += 1
    return count
