"""Booking a service: asked for, answered by the provider, done, then paid outside and recorded."""
import datetime as dt

from django.db import transaction
from django.db.models import CharField, OuterRef, Q, QuerySet, Subquery, Value
from django.db.models.functions import Coalesce
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError

from smly.constants import Constants
from smly_apps.access.permission_registry import Perm
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.views.common import money_rows
from smly_apps.organizations.dates import local_time, past_date, zone_of
from smly_apps.residents.access import current_occupancies
from smly_apps.residents.models import Occupancy
from smly_apps.service_providers.access import full_societies, member_societies
from smly_apps.service_providers.models import ProviderService, ServiceBooking, ServiceProvider
from smly_apps.service_providers.release import lapsed, tell
from smly_apps.service_providers.views.common import audit
from smly_apps.staff.models import Staff
from smly_apps.units.views.common import lock_society
from smly_apps.visitors.access import resident_visits, viewer_occupancies
from smly_apps.visitors.views.common import request_digest

Status = ServiceBooking.Status
BOOK_AHEAD = dt.timedelta(days=365)

COLUMNS = {
    "id": "bookingId",
    "society_id": "societyId",
    "provider_id": "providerId",
    "provider__business_name": "businessName",
    "provider__phone": "providerPhone",
    "service_id": "serviceId",
    "service__name": "serviceName",
    "flat_id": "flatId",
    "flat__number": "flatNumber",
    "flat__building__name": "buildingName",
    "preferred_at": "preferredAt",
    "notes": "notes",
    "status": "status",
    "quoted_price": "quotedPrice",
    "final_amount": "finalAmount",
    "decline_reason": "declineReason",
    "answered_at": "answeredAt",
    "completed_at": "completedAt",
    "paid_amount": "paidAmount",
    "paid_on": "paidOn",
    "paid_method": "paidMethod",
    "created_at": "createdAt",
}
# For managers and the provider doing the work; residents never see account names (ADR 035).
CONTACT_COLUMNS = {**COLUMNS, "booker_name": "bookedBy", "booker_phone": "bookedByPhone"}


def _managed(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.provider_manage,)).society_ids


def provider_of(scope: TenantScope, user) -> Q:
    """The caller's own work."""
    return Q(provider__user=user, provider__is_active=True, society_id__in=scope.society_ids)


def visible_bookings(scope: TenantScope, user) -> QuerySet:
    own = resident_visits(viewer_occupancies(user, member_societies(scope)))
    return ServiceBooking.objects.filter(
        Q(society_id__in=full_societies(scope)) | own | provider_of(scope, user)
    )


def _with_booker(queryset: QuerySet) -> QuerySet:
    """The name and contact the booking's own society typed, never another society's (ADR 035)."""
    user, society = OuterRef("booked_by"), OuterRef("society_id")
    typed = (
        (Occupancy.objects.filter(resident__user=user, society=society), "entered_name", "entered_contact"),
        (Staff.objects.filter(user=user, society=society).exclude(phone=""), "name", "phone"),
        (ServiceProvider.objects.filter(user=user, society=society), "contact_person", "phone"),
    )
    names = [Subquery(found.order_by("-pk").values(name)[:1]) for found, name, _ in typed]
    contacts = [Subquery(found.order_by("-pk").values(contact)[:1]) for found, _, contact in typed]
    return queryset.annotate(
        booker_name=Coalesce(*names, "booked_by__name", output_field=CharField()),
        booker_phone=Coalesce(*contacts, "booked_by__phone", Value(""), output_field=CharField()),
    )


def rows(ids: list, scope: TenantScope, user, values: str = "") -> list:
    full = full_societies(scope)
    queryset = _with_booker(ServiceBooking.objects.filter(pk__in=ids))
    found = {r["id"]: r for r in queryset.values(*CONTACT_COLUMNS, "provider__user_id")}
    result = []
    for pk in ids:
        row = found[pk]
        # A provider needs the person only while there is work to do or money to settle.
        working = row["provider__user_id"] == user.pk and row["status"] not in (Status.CANCELLED, Status.DECLINED)
        if "@" in row["booker_phone"]:
            row["booker_phone"] = None
        columns = CONTACT_COLUMNS if row["society_id"] in full or working else COLUMNS
        result.append(money_rows([{name: row[name] for name in columns}], columns, values)[0])
    return result


class BookingView:
    data_get = "Data fetched successfully"
    data_create = "Booking requested"
    data_repeat = "This booking was already made"
    data_accept = "Booking accepted"
    data_decline = "Booking declined"
    data_complete = "Booking completed"
    data_cancel = "Booking cancelled"
    data_paid = "Payment recorded"

    def get_all_extract(self, params: GetAll, scope: TenantScope, user, queryset=None):
        queryset = visible_bookings(scope, user) if queryset is None else queryset
        queryset = apply_list_params(
            queryset.order_by("-created_at", "-pk"), params,
            search_fields=("service__name", "provider__business_name", "flat__number"),
        )
        ids, meta = paginate(queryset.values_list("pk", flat=True), params)
        return success_response(self.data_get, {"data": rows(ids, scope, user, params.values), **meta})

    def get_extract(self, scope: TenantScope, user, booking_id: int):
        if not visible_bookings(scope, user).filter(pk=booking_id).exists():
            raise Http404
        return success_response(self.data_get, rows([booking_id], scope, user)[0])

    def create_extract(self, params, key: str, scope: TenantScope, actor):
        digest = request_digest(key, params)
        found = ProviderService.objects.for_scope(scope).filter(pk=params.service_id).first()
        if found is None:
            raise Http404
        with transaction.atomic():
            # Held so that a retry, a move-out or a deactivation cannot slip in between.
            lock_society(scope, found.society_id)
            if key:
                earlier = ServiceBooking.objects.filter(
                    society_id=found.society_id, booked_by=actor, idempotency_key=key
                ).first()
                if earlier:
                    if earlier.request_hash != digest:
                        raise Conflict(Constants.request_key_reused)
                    return success_response(self.data_repeat, rows([earlier.pk], scope, actor)[0])
            booking = self._book(params, scope, actor, found.pk, key, digest)
        return success_response(
            self.data_create, rows([booking.pk], scope, actor)[0], status.HTTP_201_CREATED
        )

    def _book(self, params, scope, actor, service_id: int, key: str, digest: str) -> ServiceBooking:
        service = ProviderService.objects.select_related(
            "provider", "category", "society__organization"
        ).get(pk=service_id)
        flat = None
        if params.flat_id:
            home = (
                current_occupancies(actor, {service.society_id})
                .filter(flat_id=params.flat_id, lives_here=True)
                .select_related("flat")
                .first()
            )
            if home is None:
                raise Http404
            flat = home.flat
        elif service.society_id not in _managed(scope):
            raise Http404
        if not (service.is_active and service.provider.is_active and service.category.is_active):
            raise Conflict(Constants.service_unavailable)
        preferred = local_time(params.preferred_at, service.society)
        if preferred and preferred <= timezone.now():
            raise ValidationError({"preferred_at": "Choose a time that is still to come"})
        if preferred and preferred > timezone.now() + BOOK_AHEAD:
            raise ValidationError({"preferred_at": "Choose a time within one year"})
        booking = ServiceBooking.objects.create(
            society=service.society, provider=service.provider, service=service, flat=flat,
            booked_by=actor, preferred_at=preferred, notes=params.notes, quoted_price=service.price,
            idempotency_key=key, request_hash=digest if key else "",
        )
        audit("booking_requested", booking, actor, {"service_id": service.pk})
        tell("booking_requested", booking, service.provider.user_id, f"New booking: {service.name}")
        return booking

    # The provider's side.

    def accept_extract(self, params, scope: TenantScope, actor, booking_id: int):
        def change(booking):
            if lapsed(booking):
                raise Conflict(Constants.booking_lapsed)
            booking.status, booking.answered_at = Status.ACCEPTED, timezone.now()
            if params.quoted_price is not None:
                booking.quoted_price = params.quoted_price

        return self._answer(scope, actor, booking_id, (Status.REQUESTED,), "accepted", change, self.data_accept)

    def decline_extract(self, params, scope: TenantScope, actor, booking_id: int):
        """Also how a provider backs out of a booking already accepted."""
        def change(booking):
            booking.status, booking.answered_at = Status.DECLINED, timezone.now()
            booking.decline_reason = params.reason

        allowed = (Status.REQUESTED, Status.ACCEPTED)
        return self._answer(scope, actor, booking_id, allowed, "declined", change, self.data_decline)

    def complete_extract(self, params, scope: TenantScope, actor, booking_id: int):
        def change(booking):
            booking.status, booking.completed_at = Status.COMPLETED, timezone.now()
            booking.final_amount = params.final_amount

        return self._answer(
            scope, actor, booking_id, (Status.ACCEPTED,), "completed", change, self.data_complete
        )

    def _answer(self, scope, actor, booking_id: int, allowed: tuple, word: str, change, message: str):
        with transaction.atomic():
            booking = self.locked(ServiceBooking.objects.filter(provider_of(scope, actor)), booking_id)
            if booking.status not in allowed:
                raise Conflict(Constants.booking_wrong_state)
            change(booking)
            booking.save()
            audit(f"booking_{word}", booking, actor, {"status": booking.status})
            body = f"Your booking for {booking.service.name} was {word}"
            if word == "accepted" and booking.quoted_price is not None:
                body += f" at {booking.quoted_price}"
            if word == "completed" and booking.final_amount is not None:
                body += f". Final amount {booking.final_amount}"
            tell(f"booking_{word}", booking, booking.booked_by_id, body)
        return success_response(message, rows([booking.pk], scope, actor)[0])

    # The side that booked.

    def cancel_extract(self, scope: TenantScope, actor, booking_id: int):
        with transaction.atomic():
            booking = self.locked(self.booked_by(scope, actor), booking_id)
            if booking.status not in (Status.REQUESTED, Status.ACCEPTED):
                raise Conflict(Constants.booking_wrong_state)
            booking.status = Status.CANCELLED
            booking.save()
            audit("booking_cancelled", booking, actor, {"status": booking.status})
            where = f", flat {booking.flat.number}" if booking.flat_id else ""
            body = f"The booking for {booking.service.name}{where} was cancelled"
            tell("booking_cancelled", booking, booking.provider.user_id, body)
        return success_response(self.data_cancel, rows([booking.pk], scope, actor)[0])

    def payment_extract(self, params, scope: TenantScope, actor, booking_id: int):
        with transaction.atomic():
            booking = self.locked(self.booked_by(scope, actor), booking_id)
            if booking.status != Status.COMPLETED:
                raise Conflict(Constants.booking_wrong_state)
            if booking.paid_on and not params.confirm:
                raise Conflict(Constants.booking_paid)
            old = None
            if booking.paid_on:
                old = {"amount": booking.paid_amount, "method": booking.paid_method, "paid_on": booking.paid_on}
            paid_on = past_date(booking.society, params.paid_on, "paid_on")
            if paid_on < booking.created_at.astimezone(zone_of(booking.society)).date():
                raise ValidationError({"paid_on": "The date cannot be before the booking"})
            booking.paid_amount, booking.paid_method, booking.paid_on = params.amount, params.method, paid_on
            booking.save()
            new = {"amount": booking.paid_amount, "method": booking.paid_method, "paid_on": paid_on}
            record_audit(
                action="booking_payment_recorded", entity=booking, actor=actor, new_values=new, old_values=old,
                organization_id=booking.organization_id, society_id=booking.society_id,
            )
        return success_response(self.data_paid, rows([booking.pk], scope, actor)[0])

    @staticmethod
    def booked_by(scope: TenantScope, user) -> QuerySet:
        """A flat's booking belongs to who made it, while they live there; the society's to its managers."""
        flats = current_occupancies(user, scope.society_ids).filter(lives_here=True).values("flat_id")
        return ServiceBooking.objects.filter(
            Q(booked_by=user, flat_id__in=flats) | Q(flat__isnull=True, society_id__in=_managed(scope))
        )

    @staticmethod
    def locked(queryset: QuerySet, booking_id: int) -> ServiceBooking:
        booking = (
            queryset.select_for_update(of=("self",), no_key=True)
            .select_related("provider", "service", "flat", "society__organization")
            .filter(pk=booking_id)
            .first()
        )
        if booking is None:
            raise Http404
        return booking
