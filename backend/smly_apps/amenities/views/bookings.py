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
from smly_apps.amenities import release
from smly_apps.amenities.access import (
    booking_occupancies,
    full_societies,
    managed_societies,
    own_bookings,
    visible_bookings,
)
from smly_apps.amenities.models import HELD, Amenity, AmenityBooking
from smly_apps.amenities.rules import instant, length, within
from smly_apps.amenities.slots import has_room
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.names import shown_names
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.views.common import money_rows
from smly_apps.maintenance.models import BillLine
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
    fields = [column for column in STAFF_COLUMNS if not column.endswith("_by__name")]
    found = {
        r["id"]: r
        for r in AmenityBooking.objects.filter(pk__in=ids).values(*fields, "booked_by_id", "decided_by_id")
    }
    shown_names([row for row in found.values() if row["society_id"] in full], ("booked_by", "decided_by"))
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
    start = instant(params.date, params.start_time, zone)
    end = instant(params.date, params.end_time, zone)
    if start is None or end is None:
        raise ValidationError({"start_time": "That time does not exist on this day: the clocks change"})
    if params.end_time <= params.start_time:
        raise ValidationError({"end_time": "The end must be after the start"})
    if params.start_time < amenity.opens_at or params.end_time > amenity.closes_at:
        raise ValidationError({"start_time": "Outside the opening hours"})
    if length(start, end) > dt.timedelta(minutes=amenity.max_minutes):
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


def _flat_room(amenity: Amenity, flat: Flat, start, end, manager: bool, ignore: int | None = None) -> None:
    """One flat does not hold the same time twice, nor more upcoming bookings than the amenity allows."""
    held = AmenityBooking.objects.filter(amenity=amenity, flat=flat, status__in=HELD).exclude(pk=ignore)
    if held.filter(starts_at__lt=end, ends_at__gt=start).exists():
        raise Conflict(Constants.amenity_flat_overlap)
    if not manager and held.filter(ends_at__gt=timezone.now()).count() >= amenity.per_flat_limit:
        raise Conflict(
            f"This flat already has {amenity.per_flat_limit} upcoming booking(s) here, the most allowed"
        )


def _line_text(booking: AmenityBooking) -> str:
    return f"{booking.amenity.name} on {booking.starts_at.astimezone(zone_of(booking.society)):%d %b %Y}"


def _bill(booking: AmenityBooking, actor) -> None:
    """Raises the fee on the flat, once, when the booking is confirmed."""
    if not booking.fee or booking.bill_id:
        return
    amenity = booking.amenity
    line = {"category_id": booking.category_id or amenity.category_id, "amount": booking.fee,
            "description": _line_text(booking)}
    fund_id = booking.fund_id or amenity.fund_id
    booking.bill = BillView().add(booking.society, booking.flat, fund_id, [line], actor)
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
            if not flat.is_active:
                raise Conflict(Constants.flat_inactive)
            start, end = _times(amenity, params)
            _flat_room(amenity, flat, start, end, manager)
            _take_place(amenity, start, end)
            # A manager's booking needs no one else's approval.
            waits = amenity.needs_approval and not manager
            booking = AmenityBooking.objects.create(
                society=society, amenity=amenity, flat=flat, booked_by=user, starts_at=start, ends_at=end,
                status=Status.PENDING if waits else Status.APPROVED, fee=amenity.fee,
                fund_id=amenity.fund_id if amenity.fee else None,
                category_id=amenity.category_id if amenity.fee else None,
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
            _flat_room(booking.amenity, booking.flat, start, end, manager=True, ignore=booking.pk)
            _take_place(booking.amenity, start, end, ignore=booking.pk)
            booking.starts_at, booking.ends_at = start, end
            booking.save(update_fields=["starts_at", "ends_at", "updated_at"])
            if booking.bill_id:
                BillLine.objects.filter(bill_id=booking.bill_id).update(description=_line_text(booking))
            _audit("amenity_booking_moved", booking, actor)
            _tell(booking, "changed", [booking.booked_by_id])
        return self._answer(self.data_move, booking, scope, actor)

    def approve_extract(self, scope: TenantScope, actor, booking_id: int):
        with transaction.atomic():
            booking = self._locked(scope, booking_id, (Status.PENDING,))
            others = AmenityBooking.objects.filter(
                amenity=booking.amenity, status=Status.APPROVED,
                starts_at__lt=booking.ends_at, ends_at__gt=booking.starts_at,
            ).values_list("starts_at", "ends_at")
            room = has_room(list(others), booking.amenity.capacity, booking.starts_at, booking.ends_at)
            if not (room and within(booking.amenity, booking) and booking.flat.is_active):
                raise Conflict(Constants.booking_no_longer_fits)
            booking.status, booking.decided_by = Status.APPROVED, actor
            booking.save(update_fields=["status", "decided_by", "updated_at"])
            _bill(booking, actor)
            _audit("amenity_booking_approved", booking, actor)
            _tell(booking, "approved", [booking.booked_by_id])
        return self._answer(self.data_approve, booking, scope, actor)

    def reject_extract(self, params, scope: TenantScope, actor, booking_id: int):
        with transaction.atomic():
            booking = self._locked(scope, booking_id, (Status.PENDING,), late=True)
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
            booking = self._locked(scope, booking_id, HELD, late=True)
            release.cancel(booking, params.reason, user, decided_by=user if manager else None)
            if booking.booked_by_id != user.pk:
                _tell(booking, "cancelled", [booking.booked_by_id])
        return self._answer(self.data_cancel, booking, scope, user)

    @staticmethod
    def _locked(scope: TenantScope, booking_id: int, states: tuple, late: bool = False) -> AmenityBooking:
        """The society lock first, then the booking, which must be in `states` and still ahead.

        `late` lets an unanswered request be closed after its time has passed.
        """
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
        passed = booking.starts_at <= timezone.now() and not (late and booking.status == Status.PENDING)
        if booking.status not in states or passed:
            raise Conflict(Constants.amenity_booking_state)
        return booking

    @staticmethod
    def _answer(message: str, booking: AmenityBooking, scope: TenantScope, user):
        return success_response(message, booking_rows([booking.pk], scope, user)[0])
