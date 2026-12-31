"""Times on the society's clock, and which bookings still keep the amenity's rules."""
import datetime as dt

from django.utils import timezone

from smly_apps.amenities.models import HELD, Amenity, AmenityBooking
from smly_apps.amenities.slots import has_room
from smly_apps.organizations.dates import zone_of

SHAPE = ("opens_at", "closes_at", "capacity", "max_minutes", "is_active")
"""The amenity fields a booking already made can stop fitting."""


def instant(day: dt.date, at: dt.time, zone) -> dt.datetime | None:
    """The moment, or None when the clocks skip that time."""
    value = dt.datetime.combine(day, at, zone)
    back = value.astimezone(dt.timezone.utc).astimezone(zone)
    return value if back.replace(tzinfo=None) == value.replace(tzinfo=None) else None


def length(start: dt.datetime, end: dt.datetime) -> dt.timedelta:
    """Real time passed: within one zone Python would subtract the clock readings."""
    return end.astimezone(dt.timezone.utc) - start.astimezone(dt.timezone.utc)


def within(amenity: Amenity, booking: AmenityBooking) -> bool:
    """In use, inside the opening hours and no longer than allowed."""
    zone = zone_of(amenity.society)
    start, end = booking.starts_at.astimezone(zone), booking.ends_at.astimezone(zone)
    return (
        amenity.is_active
        and start.time() >= amenity.opens_at
        and end.time() <= amenity.closes_at
        and length(start, end) <= dt.timedelta(minutes=amenity.max_minutes)
    )


def misfits(amenity: Amenity) -> set:
    """Upcoming bookings the amenity would no longer accept; the earliest made keep their places."""
    bookings = AmenityBooking.objects.filter(
        amenity=amenity, status__in=HELD, starts_at__gt=timezone.now()
    ).order_by("created_at", "pk")
    kept, out = [], set()
    for booking in bookings:
        span = (booking.starts_at, booking.ends_at)
        if within(amenity, booking) and has_room(kept, amenity.capacity, *span):
            kept.append(span)
        else:
            out.add(booking.pk)
    return out
