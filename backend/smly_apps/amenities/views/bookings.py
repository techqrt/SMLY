"""Bookings. Every write holds the society lock, so two requests cannot take the last place."""
import datetime as dt

from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError

from smly.constants import Constants
from smly_apps.access.holders import holders_of
from smly_apps.access.permission_registry import Perm
from smly_apps.amenities.access import (
    booking_occupancies,
    full_societies,
    managed_societies,
    own_bookings,
    visible_bookings,
)
from smly_apps.amenities.models import HELD, Amenity, AmenityBooking
from smly_apps.amenities.slots import has_room
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.views.common import money_rows
from smly_apps.maintenance.models import Bill
from smly_apps.maintenance.views.bill import BillView
from smly_apps.notifications.events import publish
from smly_apps.organizations.dates import today, zone_of
from smly_apps.units.models import Flat
from smly_apps.units.views.common import lock_society

Status = AmenityBooking.Status
COLUMNS = {
    "id": "amenityBookingId",
    "society_id": "societyId",
    "amenity_id": "amenityId",
    "amenity__name": "amenityName",
    "flat_id": "flatId",
    "flat__number": "flatNumber",
    "starts_at": "startsAt",
    "ends_at": "endsAt",
    "status": "status",
    "reason": "reason",
    "fee": "fee",
    "bill_id": "billId",
    "created_at": "createdAt",
}
# Residents never see account names (ADR 035).
STAFF_COLUMNS = {**COLUMNS, "booked_by__name": "bookedBy", "decided_by__name": "decidedBy"}


def booking_rows(ids: list, scope: TenantScope, user, values: str = "") -> list:
    full = full_societies(scope)
    found = {
        r["id"]: r for r in AmenityBooking.objects.filter(pk__in=ids).values(*STAFF_COLUMNS, "booked_by_id")
    }
    result = []
    for pk in ids:
        row = found[pk]
        columns = STAFF_COLUMNS if row["society_id"] in full else COLUMNS
        data = money_rows([{name: row[name] for name in columns}], columns, values)[0]
        if not values:
            data["mine"] = row["booked_by_id"] == user.pk
        result.append(data)
    return result


def _audit(action: str, booking: AmenityBooking, actor) -> None:
    record_audit(
        action=action, entity=booking, actor=actor,
        new_values={"status": booking.status, "starts_at": booking.starts_at.isoformat()},
        organization_id=booking.organization_id, society_id=booking.society_id,
    )


def _tell(booking: AmenityBooking, what: str, users: list) -> None:
    local = booking.starts_at.astimezone(zone_of(booking.society))
    publish(
        f"booking_amenity_{what}",
        {"amenityBookingId": booking.pk, "societyId": booking.society_id},
        [], users=users, title=f"{booking.amenity.name}: {what}", body=f"{local:%d %b %Y, %H:%M}",
    )


def _times(amenity: Amenity, params) -> tuple:
    """The wall-clock request as instants, checked against the amenity's limits."""
    zone = zone_of(amenity.society)
    start = dt.datetime.combine(params.date, params.start_time, zone)
    end = dt.datetime.combine(params.date, params.end_time, zone)
    if end <= start:
        raise ValidationError({"end_time": "The end must be after the start"})
    if params.start_time < amenity.opens_at or params.end_time > amenity.closes_at:
        raise ValidationError({"start_time": "Outside the opening hours"})
    if (end - start) > dt.timedelta(minutes=amenity.max_minutes):
        raise ValidationError({"end_time": f"At most {amenity.max_minutes} minutes"})
    if start <= timezone.now():
        raise ValidationError({"date": "Give a time in the future"})
    if params.date > today(amenity.society) + dt.timedelta(days=amenity.days_ahead):
        raise ValidationError({"date": f"At most {amenity.days_ahead} days ahead"})
    return start, end


def _take_place(amenity: Amenity, start, end, ignore: int | None = None) -> None:
    held = AmenityBooking.objects.filter(
        amenity=amenity, status__in=HELD, starts_at__lt=end, ends_at__gt=start
    ).exclude(pk=ignore)
    if not has_room(list(held.values_list("starts_at", "ends_at")), amenity.capacity, start, end):
        raise Conflict(Constants.amenity_full)


def _bill(booking: AmenityBooking, actor) -> None:
    """Raises the fee on the flat, once, when the booking is confirmed."""
    if not booking.fee or booking.bill_id:
        return
    amenity = booking.amenity
    when = f"{booking.starts_at.astimezone(zone_of(booking.society)):%d %b %Y}"
    line = {"category_id": amenity.category_id, "amount": booking.fee,
            "description": f"{amenity.name} on {when}"}
    booking.bill = BillView().add(booking.society, booking.flat, amenity.fund_id, [line], actor)
    booking.save(update_fields=["bill", "updated_at"])


class BookingView:
    data_get = "Data fetched successfully"
    data_create = "Booking made"
    data_move = "Booking changed"
    data_approve = "Booking approved"
    data_reject = "Booking rejected"
    data_cancel = "Booking cancelled"

    def get_all_extract(self, params: GetAll, scope: TenantScope, user, mine: bool = False):
        bookings = (
            AmenityBooking.objects.filter(own_bookings(scope, user)) if mine else visible_bookings(scope, user)
        )
        queryset = apply_list_params(bookings.order_by("-starts_at", "-pk"), params, date_field="starts_at")
        found, meta = paginate(queryset.values_list("pk", flat=True), params)
        data = booking_rows(found, scope, user, params.values)
        return success_response(self.data_get, {"data": data, **meta})

    def get_extract(self, scope: TenantScope, user, booking_id: int):
        if not visible_bookings(scope, user).filter(pk=booking_id).exists():
            raise Http404
        return success_response(self.data_get, booking_rows([booking_id], scope, user)[0])

    def create_extract(self, params, scope: TenantScope, user):
        managed = managed_societies(scope)
        with transaction.atomic():
            found = Amenity.objects.filter(pk=params.amenity_id, society_id__in=scope.society_ids).first()
            if found is None:
                raise Http404
            society = lock_society(scope, found.society_id)
            amenity = Amenity.objects.get(pk=found.pk)
            amenity.society = society
            flat = Flat.objects.filter(pk=params.flat_id, society=society).first()
            manager = society.pk in managed
            own = booking_occupancies(user, [society.pk]).filter(flat_id=params.flat_id).exists()
            if flat is None or not (manager or own):
                raise Http404
            if not amenity.is_active:
                raise Conflict(Constants.amenity_inactive)
            start, end = _times(amenity, params)
            _take_place(amenity, start, end)
            # A manager's booking needs no one else's approval.
            waits = amenity.needs_approval and not manager
            booking = AmenityBooking.objects.create(
                society=society, amenity=amenity, flat=flat, booked_by=user, starts_at=start, ends_at=end,
                status=Status.PENDING if waits else Status.APPROVED, fee=amenity.fee,
            )
            _audit("amenity_booked", booking, user)
            if waits:
                _tell(booking, "requested", holders_of(society.pk, Perm.amenity_manage))
            else:
                _bill(booking, user)
        return success_response(
            self.data_create, booking_rows([booking.pk], scope, user)[0], status.HTTP_201_CREATED
        )

    def move_extract(self, params, scope: TenantScope, actor, booking_id: int):
        """`scope` is narrowed to who may manage. The fee and the bill stay."""
        with transaction.atomic():
            booking = self._locked(scope, booking_id, HELD)
            start, end = _times(booking.amenity, params)
            _take_place(booking.amenity, start, end, ignore=booking.pk)
            booking.starts_at, booking.ends_at = start, end
            booking.save(update_fields=["starts_at", "ends_at", "updated_at"])
            _audit("amenity_booking_moved", booking, actor)
            _tell(booking, "changed", [booking.booked_by_id])
        return self._answer(self.data_move, booking, scope, actor)

    def approve_extract(self, scope: TenantScope, actor, booking_id: int):
        with transaction.atomic():
            booking = self._locked(scope, booking_id, (Status.PENDING,))
            booking.status, booking.decided_by = Status.APPROVED, actor
            booking.save(update_fields=["status", "decided_by", "updated_at"])
            _bill(booking, actor)
            _audit("amenity_booking_approved", booking, actor)
            _tell(booking, "approved", [booking.booked_by_id])
        return self._answer(self.data_approve, booking, scope, actor)

    def reject_extract(self, params, scope: TenantScope, actor, booking_id: int):
        with transaction.atomic():
            booking = self._locked(scope, booking_id, (Status.PENDING,))
            booking.status, booking.decided_by, booking.reason = Status.REJECTED, actor, params.reason
            booking.save(update_fields=["status", "decided_by", "reason", "updated_at"])
            _audit("amenity_booking_rejected", booking, actor)
            _tell(booking, "rejected", [booking.booked_by_id])
        return self._answer(self.data_reject, booking, scope, actor)

    def cancel_extract(self, params, scope: TenantScope, user, booking_id: int):
        """By whoever booked, while they still see it, or by a manager."""
        with transaction.atomic():
            seen = visible_bookings(scope, user).filter(pk=booking_id).first()
            if seen is None:
                raise Http404
            manager = seen.society_id in managed_societies(scope)
            own = (
                seen.booked_by_id == user.pk
                and AmenityBooking.objects.filter(own_bookings(scope, user), pk=seen.pk).exists()
            )
            if not (manager or own):
                raise Http404
            booking = self._locked(scope, booking_id, HELD)
            booking.status, booking.reason = Status.CANCELLED, params.reason
            booking.decided_by = user if manager else booking.decided_by
            booking.save(update_fields=["status", "reason", "decided_by", "updated_at"])
            if booking.bill_id:
                bills = BillView()
                bill = (
                    Bill.objects.select_for_update(of=("self",), no_key=True)
                    .select_related("society__organization")
                    .get(pk=booking.bill_id)
                )
                # A bill with money on it stays; the admin refunds it through payments.
                if bill.status != Bill.Status.CANCELLED and not bills.has_money(bill):
                    bills.cancel(bill, "Amenity booking cancelled", user)
            _audit("amenity_booking_cancelled", booking, user)
            if booking.booked_by_id != user.pk:
                _tell(booking, "cancelled", [booking.booked_by_id])
        return self._answer(self.data_cancel, booking, scope, user)

    @staticmethod
    def _locked(scope: TenantScope, booking_id: int, states: tuple) -> AmenityBooking:
        """The society lock first, then the booking; only one still ahead and in `states`."""
        found = AmenityBooking.objects.filter(pk=booking_id, society_id__in=scope.society_ids).first()
        if found is None:
            raise Http404
        society = lock_society(scope, found.society_id)
        booking = (
            AmenityBooking.objects.select_for_update(of=("self",))
            .select_related("amenity", "flat")
            .get(pk=booking_id)
        )
        booking.society = booking.amenity.society = society
        if booking.status not in states or booking.starts_at <= timezone.now():
            raise Conflict(Constants.amenity_booking_state)
        return booking

    @staticmethod
    def _answer(message: str, booking: AmenityBooking, scope: TenantScope, user):
        return success_response(message, booking_rows([booking.pk], scope, user)[0])
