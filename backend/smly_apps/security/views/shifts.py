"""Duty shifts and the guard's check-in and check-out. Writes hold the society lock."""
import datetime as dt

from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.common.exceptions import Conflict
from smly_apps.common.files import IMAGES, check_upload
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.notifications.events import publish_guard
from smly_apps.organizations.dates import today, zone_of
from smly_apps.security.dataclasses.request import CreateShiftRequest
from smly_apps.security.models import GuardShift
from smly_apps.security.views.common import (
    CHECKOUT_GRACE,
    EARLY,
    audit,
    find_gate,
    local_time,
    own_shift,
    shift_rows,
    signed_link,
    stored_name,
    visible_shifts,
)
from smly_apps.staff.models import Staff
from smly_apps.units.views.common import lock_society

LATE_CORRECTION = dt.timedelta(hours=24)
FURTHEST = dt.timedelta(days=365)


def _not_too_far(society, day: dt.date, field: str = "date") -> None:
    if day > today(society) + FURTHEST:
        raise ValidationError({field: "Shifts are planned at most a year ahead"})


def _period(society, day: dt.date, start: dt.time, end: dt.time) -> tuple:
    """Read in the society's timezone. An end at or before the start is on the next day."""
    zone = zone_of(society)
    last = day if end > start else day + dt.timedelta(days=1)
    return dt.datetime.combine(day, start, zone), dt.datetime.combine(last, end, zone)


def _guard(society_id: int, staff_id: int) -> Staff:
    staff = Staff.objects.filter(pk=staff_id, society_id=society_id, staff_type=Staff.Type.GUARD).first()
    if staff is None:
        raise Http404
    if staff.left_on:
        raise Conflict(Constants.guard_left)
    return staff


def _check_free(staff_id: int, starts_at, ends_at, but: int | None = None) -> None:
    clash = GuardShift.objects.filter(
        staff_id=staff_id, cancelled_at__isnull=True, starts_at__lt=ends_at, ends_at__gt=starts_at
    ).exclude(pk=but)
    if clash.exists():
        raise Conflict(Constants.shift_overlap)


class ShiftView:
    data_get = "Data fetched successfully"
    data_create = "Shifts created successfully"
    data_update = "Shift updated successfully"
    data_in = "Checked in"
    data_out = "Checked out"
    data_link = "Link created"

    def get_all_extract(self, params: GetAll, scope: TenantScope, user, attendance: bool = False) -> Response:
        queryset = visible_shifts(scope, user)
        if attendance:
            # Duty that has been started, or whose start has passed.
            queryset = queryset.filter(
                Q(checked_in_at__isnull=False) | Q(starts_at__lte=timezone.now()), cancelled_at__isnull=True
            )
        queryset = apply_list_params(queryset.order_by("-starts_at", "-pk"), params, date_field="starts_at")
        ids, meta = paginate(queryset.values_list("pk", flat=True), params)
        return success_response(self.data_get, {"data": shift_rows(ids, params.values), **meta})

    def get_extract(self, scope: TenantScope, user, shift_id: int) -> Response:
        if not visible_shifts(scope, user).filter(pk=shift_id).exists():
            raise Http404
        return success_response(self.data_get, shift_rows([shift_id])[0])

    def create_extract(self, params: CreateShiftRequest, scope: TenantScope, actor) -> Response:
        staff = Staff.objects.for_scope(scope).filter(pk=params.guard_id).first()
        if staff is None:
            raise Http404
        with transaction.atomic():
            society = lock_society(scope, staff.society_id)
            staff = _guard(society.pk, params.guard_id)
            gate = find_gate(society.pk, params.gate_id)
            if not gate.is_active:
                raise Conflict(Constants.gate_inactive)
            _not_too_far(society, params.repeat_until or params.date, "repeat_until" if params.repeat_until else "date")
            ids = []
            days = ((params.repeat_until or params.date) - params.date).days + 1
            for offset in range(days):
                day = params.date + dt.timedelta(days=offset)
                starts_at, ends_at = _period(society, day, params.start_time, params.end_time)
                if ends_at <= timezone.now():
                    raise ValidationError({"date": "The shift is already over"})
                _check_free(staff.pk, starts_at, ends_at)
                shift = GuardShift.objects.create(
                    society=society, staff=staff, gate=gate, starts_at=starts_at, ends_at=ends_at,
                    created_by=actor,
                )
                ids.append(shift.pk)
            audit("shifts_created", shift, actor, {"shift_ids": ids, "guard_id": staff.pk, "gate_id": gate.pk})
        return success_response(self.data_create, {"shifts": shift_rows(ids)}, status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, shift_id: int) -> Response:
        found = GuardShift.objects.for_scope(scope).filter(pk=shift_id).first()
        if found is None:
            raise Http404
        with transaction.atomic():
            society = lock_society(scope, found.society_id)
            shift = GuardShift.objects.select_for_update(no_key=True).get(pk=shift_id)
            if shift.cancelled_at:
                raise Conflict(Constants.shift_cancelled)
            fields = ("staff_id", "gate_id", "starts_at", "ends_at", "checked_in_at", "checked_out_at",
                      "cancelled_at", "correction_reason")
            old = {name: getattr(shift, name) for name in fields}
            if changes.get("cancelled"):
                if shift.checked_in_at or shift.starts_at <= timezone.now():
                    raise Conflict(Constants.shift_started)
                shift.cancelled_at = timezone.now()
            self._reschedule(society, shift, changes)
            self._correct(society, shift, changes)
            new = {name: getattr(shift, name) for name in fields if getattr(shift, name) != old[name]}
            if new:
                shift.save()
                audit("shift_updated", shift, actor, new, {name: old[name] for name in new})
        return success_response(self.data_update, shift_rows([shift_id])[0])

    def check_in_extract(self, photo, scope: TenantScope, actor, shift_id: int) -> Response:
        _, suffix, _ = check_upload(photo, IMAGES, "photo")
        with transaction.atomic():
            shift = own_shift(scope, actor, shift_id, lock=True)
            if shift.cancelled_at:
                raise Conflict(Constants.shift_cancelled)
            if shift.checked_in_at:
                raise Conflict(Constants.already_checked_in)
            now = timezone.now()
            if not shift.starts_at - EARLY <= now <= shift.ends_at:
                raise Conflict(Constants.checkin_closed)
            photo.name = stored_name(suffix)
            shift.checked_in_at, shift.check_in_photo = now, photo
            shift.save()
            audit("shift_check_in", shift, actor, {"checked_in_at": now})
            publish_guard("shift_check_in", shift.society_id, {"shiftId": shift.pk})
        return success_response(self.data_in, shift_rows([shift_id])[0])

    def check_out_extract(self, scope: TenantScope, actor, shift_id: int) -> Response:
        with transaction.atomic():
            shift = own_shift(scope, actor, shift_id, lock=True)
            if not shift.checked_in_at:
                raise Conflict(Constants.not_checked_in)
            if shift.checked_out_at:
                raise Conflict(Constants.already_checked_out)
            if timezone.now() > shift.ends_at + CHECKOUT_GRACE:
                raise Conflict(Constants.checkout_too_late)
            shift.checked_out_at = timezone.now()
            shift.save(update_fields=["checked_out_at", "updated_at"])
            audit("shift_check_out", shift, actor, {"checked_out_at": shift.checked_out_at})
            publish_guard("shift_check_out", shift.society_id, {"shiftId": shift.pk})
        return success_response(self.data_out, shift_rows([shift_id])[0])

    def photo_extract(self, scope: TenantScope, user, shift_id: int) -> Response:
        shift = visible_shifts(scope, user).filter(pk=shift_id).first()
        if shift is None or not shift.check_in_photo:
            raise Http404
        return success_response(self.data_link, signed_link("checkin", shift.pk, user))

    @staticmethod
    def _reschedule(society, shift: GuardShift, changes: dict) -> None:
        moved = {"guard_id", "gate_id", "date", "start_time", "end_time"} & set(changes)
        if not moved:
            return
        if shift.checked_in_at or shift.cancelled_at:
            raise Conflict(Constants.shift_started)
        if shift.ends_at <= timezone.now():
            raise Conflict(Constants.shift_over)
        if "date" in changes:
            _not_too_far(society, changes["date"])
        if "guard_id" in changes:
            shift.staff = _guard(society.pk, changes["guard_id"])
        if "gate_id" in changes:
            gate = find_gate(society.pk, changes["gate_id"])
            if not gate.is_active:
                raise Conflict(Constants.gate_inactive)
            shift.gate = gate
        zone = zone_of(society)
        start, end = shift.starts_at.astimezone(zone), shift.ends_at.astimezone(zone)
        if {"date", "start_time", "end_time"} & moved:
            shift.starts_at, shift.ends_at = _period(
                society, changes.get("date", start.date()), changes.get("start_time", start.time()),
                changes.get("end_time", end.time()),
            )
            if shift.ends_at <= timezone.now():
                raise ValidationError({"date": "The shift is already over"})
        _check_free(shift.staff_id, shift.starts_at, shift.ends_at, but=shift.pk)

    @staticmethod
    def _correct(society, shift: GuardShift, changes: dict) -> None:
        if "checked_in_at" not in changes and "checked_out_at" not in changes:
            return
        if shift.cancelled_at:
            raise Conflict(Constants.shift_cancelled)
        for name in ("checked_in_at", "checked_out_at"):
            if name in changes:
                changes[name] = local_time(changes[name], society)
        checked_in = changes.get("checked_in_at", shift.checked_in_at)
        checked_out = changes.get("checked_out_at", shift.checked_out_at)
        if checked_in is None:
            raise ValidationError({"checked_in_at": "A check-out needs a check-in"})
        latest = min(timezone.now(), shift.ends_at + LATE_CORRECTION)
        for name in ("checked_in_at", "checked_out_at"):
            value = changes.get(name)
            if value and not shift.starts_at - EARLY <= value <= latest:
                raise ValidationError({name: "This is outside the shift, or in the future"})
        if checked_out and checked_out <= checked_in:
            raise ValidationError({"checked_out_at": "This is before the check-in"})
        shift.checked_in_at, shift.checked_out_at = checked_in, checked_out
        shift.correction_reason = changes["reason"]
