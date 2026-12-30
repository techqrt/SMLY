"""Ratings by whoever booked. Residents read them without names."""
from django.db import transaction
from django.db.models import Avg, Count
from django.http import Http404
from django.utils import timezone
from rest_framework import status

from smly.constants import Constants
from smly_apps.access.permission_registry import Perm
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.service_providers.access import visible_providers
from smly_apps.service_providers.models import ServiceBooking, ServiceReview
from smly_apps.service_providers.views.bookings import BookingView
from smly_apps.service_providers.views.common import audit

COLUMNS = {"id": "reviewId", "rating": "rating", "comment": "comment", "created_at": "createdAt"}
MANAGER_COLUMNS = {**COLUMNS, "booking_id": "bookingId", "hidden_at": "hiddenAt", "hidden_reason": "hiddenReason"}


def ratings(provider_ids: list) -> dict:
    found = (
        ServiceReview.objects.filter(booking__provider_id__in=provider_ids, hidden_at__isnull=True)
        .values("booking__provider_id")
        .annotate(average=Avg("rating"), count=Count("pk"))
    )
    return {r["booking__provider_id"]: (f"{r['average']:.1f}", r["count"]) for r in found}


def hidden_counts(provider_ids: list) -> dict:
    found = (
        ServiceReview.objects.filter(booking__provider_id__in=provider_ids, hidden_at__isnull=False)
        .values("booking__provider_id")
        .annotate(count=Count("pk"))
    )
    return {r["booking__provider_id"]: r["count"] for r in found}


class ReviewView:
    data_get = "Data fetched successfully"
    data_create = "Review saved"
    data_hide = "Review hidden"
    data_unhide = "Review shown again"

    def get_all_extract(self, params: GetAll, scope: TenantScope, user, provider_id: int):
        provider = visible_providers(scope, user).filter(pk=provider_id).first()
        if provider is None:
            raise Http404
        managed = scope.restrict_to_permissions((Perm.provider_manage,)).society_ids
        queryset = ServiceReview.objects.filter(booking__provider=provider)
        columns = MANAGER_COLUMNS
        if provider.society_id not in managed:
            queryset, columns = queryset.filter(hidden_at__isnull=True), COLUMNS
        queryset = apply_list_params(queryset.order_by("-created_at", "-pk"), params, search_fields=("comment",))
        found, meta = paginate(queryset.values(*columns), params)
        return success_response(self.data_get, {"data": map_rows(found, columns, params.values), **meta})

    def create_extract(self, params, scope: TenantScope, actor, booking_id: int):
        with transaction.atomic():
            booking = BookingView.locked(BookingView.booked_by(scope, actor), booking_id)
            if booking.status != ServiceBooking.Status.COMPLETED:
                raise Conflict(Constants.booking_wrong_state)
            if booking.provider.user_id == actor.pk:
                raise Conflict(Constants.own_review)
            if ServiceReview.objects.filter(booking=booking).exists():
                raise Conflict(Constants.booking_reviewed)
            row = ServiceReview.objects.create(
                society=booking.society, booking=booking, rating=params.rating, comment=params.comment
            )
            audit("review_added", row, actor, {"booking_id": booking.pk, "rating": row.rating})
        return success_response(self.data_create, self._data(row.pk), status.HTTP_201_CREATED)

    def hide_extract(self, params, scope: TenantScope, actor, review_id: int):
        with transaction.atomic():
            row = self._locked(scope, review_id)
            if row.hidden_at is None:
                row.hidden_at, row.hidden_by, row.hidden_reason = timezone.now(), actor, params.reason
                row.save()
                audit("review_hidden", row, actor, {"rating": row.rating, "reason": params.reason})
        return success_response(self.data_hide, self._data(row.pk))

    def unhide_extract(self, scope: TenantScope, actor, review_id: int):
        with transaction.atomic():
            row = self._locked(scope, review_id)
            if row.hidden_at is not None:
                row.hidden_at, row.hidden_by, row.hidden_reason = None, None, ""
                row.save()
                audit("review_unhidden", row, actor, {"rating": row.rating})
        return success_response(self.data_unhide, self._data(row.pk))

    @staticmethod
    def _locked(scope: TenantScope, review_id: int) -> ServiceReview:
        row = (
            ServiceReview.objects.for_scope(scope).select_for_update(of=("self",), no_key=True)
            .filter(pk=review_id).first()
        )
        if row is None:
            raise Http404
        return row

    @staticmethod
    def _data(review_id: int) -> dict:
        return map_rows(list(ServiceReview.objects.filter(pk=review_id).values(*COLUMNS)), COLUMNS)[0]
