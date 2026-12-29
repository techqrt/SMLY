"""Booking a service: asked for, answered by the provider, done, then paid outside and recorded."""
from django.db import transaction
from django.db.models import Q, QuerySet
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError

from smly.constants import Constants
from smly_apps.access.permission_registry import Perm
from smly_apps.common.exceptions import Conflict
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.views.common import money_rows
from smly_apps.notifications.events import publish
from smly_apps.organizations.dates import past_date
from smly_apps.residents.access import current_occupancies
from smly_apps.service_providers.access import full_societies, member_societies
from smly_apps.service_providers.models import ProviderService, ServiceBooking
from smly_apps.service_providers.views.common import audit
from smly_apps.visitors.access import resident_visits, viewer_occupancies

Status = ServiceBooking.Status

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
CONTACT_COLUMNS = {**COLUMNS, "booked_by__name": "bookedBy", "booked_by__phone": "bookedByPhone"}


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


def rows(ids: list, scope: TenantScope, user, values: str = "") -> list:
    full = full_societies(scope)
    found = {
        r["id"]: r
        for r in ServiceBooking.objects.filter(pk__in=ids).values(*CONTACT_COLUMNS, "provider__user_id")
    }
    result = []
    for pk in ids:
        row = found[pk]
        contact = row["society_id"] in full or row["provider__user_id"] == user.pk
        columns = CONTACT_COLUMNS if contact else COLUMNS
        result.append(money_rows([{name: row[name] for name in columns}], columns, values)[0])
    return result


def _tell(event: str, booking: ServiceBooking, user_id: int, body: str) -> None:
    data = {"bookingId": booking.pk, "societyId": booking.society_id}
    publish(event, data, [], users=[user_id], title="Services", body=body)


class BookingView:
    data_get = "Data fetched successfully"
    data_create = "Booking requested"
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

    def create_extract(self, params, scope: TenantScope, actor):
        service = (
            ProviderService.objects.for_scope(scope)
            .select_related("provider", "category", "society__organization")
            .filter(pk=params.service_id)
            .first()
        )
        if service is None:
            raise Http404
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
        if params.preferred_at and params.preferred_at <= timezone.now():
            raise ValidationError({"preferred_at": "Choose a time that is still to come"})
        with transaction.atomic():
            booking = ServiceBooking.objects.create(
                society=service.society, provider=service.provider, service=service, flat=flat,
                booked_by=actor, preferred_at=params.preferred_at, notes=params.notes,
                quoted_price=service.price,
            )
            audit("booking_requested", booking, actor, {"service_id": service.pk})
            _tell("booking_requested", booking, service.provider.user_id, f"New booking: {service.name}")
        return success_response(
            self.data_create, rows([booking.pk], scope, actor)[0], status.HTTP_201_CREATED
        )

    # The provider's side.

    def accept_extract(self, params, scope: TenantScope, actor, booking_id: int):
        def change(booking):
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
            _tell(f"booking_{word}", booking, booking.booked_by_id, f"Your booking was {word}")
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
            _tell("booking_cancelled", booking, booking.provider.user_id, "A booking was cancelled")
        return success_response(self.data_cancel, rows([booking.pk], scope, actor)[0])

    def payment_extract(self, params, scope: TenantScope, actor, booking_id: int):
        with transaction.atomic():
            booking = self.locked(self.booked_by(scope, actor), booking_id)
            if booking.status != Status.COMPLETED:
                raise Conflict(Constants.booking_wrong_state)
            if booking.paid_on:
                raise Conflict(Constants.booking_paid)
            booking.paid_amount, booking.paid_method = params.amount, params.method
            booking.paid_on = past_date(booking.society, params.paid_on, "paid_on")
            booking.save()
            audit("booking_payment_recorded", booking, actor, {"amount": booking.paid_amount})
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
            .select_related("provider", "society__organization")
            .filter(pk=booking_id)
            .first()
        )
        if booking is None:
            raise Http404
        return booking
