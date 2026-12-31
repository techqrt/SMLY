"""Cancelling a booking and settling its bill. The caller holds the society lock."""
from django.db.models import Q
from django.utils import timezone

from smly_apps.access.holders import holders_of
from smly_apps.access.permission_registry import Perm
from smly_apps.amenities.models import HELD, AmenityBooking
from smly_apps.audit.writer import record_audit
from smly_apps.maintenance.models import Bill
from smly_apps.maintenance.views.bill import BillView
from smly_apps.notifications.events import publish

MOVED_OUT = "The person who booked moved out"


def cancel(booking: AmenityBooking, reason: str, actor, decided_by=None) -> None:
    """A locked, held booking."""
    booking.status, booking.reason = AmenityBooking.Status.CANCELLED, reason
    booking.decided_by = decided_by or booking.decided_by
    booking.save(update_fields=["status", "reason", "decided_by", "updated_at"])
    if booking.bill_id:
        _settle(booking, actor)
    record_audit(
        action="amenity_booking_cancelled", entity=booking, actor=actor,
        new_values={"status": booking.status, "reason": reason},
        organization_id=booking.organization_id, society_id=booking.society_id,
    )


def _settle(booking: AmenityBooking, actor) -> None:
    """An unpaid bill goes. One with money on it keeps what was paid, and admins are asked to refund."""
    bills = BillView()
    bill = (
        Bill.objects.select_for_update(of=("self",), no_key=True)
        .select_related("society__organization")
        .get(pk=booking.bill_id)
    )
    if bill.status == Bill.Status.CANCELLED:
        return
    if not bills.has_money(bill):
        bills.cancel(bill, "Amenity booking cancelled", actor)
        return
    if bill.due > 0:
        bills.write_off(bill, "Amenity booking cancelled", actor)
    publish(
        "booking_amenity_refund",
        {"amenityBookingId": booking.pk, "billId": bill.pk, "societyId": booking.society_id},
        [], users=[pk for pk in holders_of(booking.society_id, Perm.amenity_manage) if pk != actor.pk],
        title=f"{booking.amenity.name}: refund due",
        body=f"Flat {booking.flat.number} paid {bill.paid_total} on bill {bill.number} for a cancelled "
        "booking. Refund it, then cancel the bill",
    )


def release(flat_id: int, user_id: int, actor) -> None:
    """A person's stay in a flat has ended: their upcoming and unanswered bookings end with it."""
    bookings = (
        AmenityBooking.objects.filter(
            Q(starts_at__gt=timezone.now()) | Q(status=AmenityBooking.Status.PENDING),
            flat_id=flat_id, booked_by_id=user_id, status__in=HELD,
        )
        .select_for_update(of=("self",))
        .select_related("amenity", "flat", "society__organization")
        .order_by("pk")
    )
    for booking in bookings:
        cancel(booking, MOVED_OUT, actor)
