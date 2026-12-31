"""Scheduling upkeep and recording that it was done."""
import datetime as dt

from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError

from smly.constants import Constants
from smly_apps.access.holders import holders_of
from smly_apps.access.permission_registry import Perm
from smly_apps.assets.access import full_societies, recording_societies, visible_assets
from smly_apps.assets.models import Asset, AssetMaintenance
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.names import known_as, shown_names
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.views.common import money_rows
from smly_apps.maintenance.billing import EARLIEST, add_months
from smly_apps.notifications.events import publish
from smly_apps.organizations.dates import past_date, today
from smly_apps.organizations.models import Society
from smly_apps.work_orders.models import WorkOrder

COLUMNS = {
    "id": "maintenanceId",
    "asset_id": "assetId",
    "title": "title",
    "due_on": "dueOn",
    "every_months": "everyMonths",
    "done_on": "doneOn",
    "done_by": "doneBy",
    "note": "note",
}
STAFF_COLUMNS = {
    **COLUMNS,
    "cost": "cost",
    "work_order_id": "workOrderId",
    "cancelled_at": "cancelledAt",
    "marked_by__name": "markedBy",
}


def _rows(ids: list, full: bool, values: str = "") -> list:
    columns = STAFF_COLUMNS if full else COLUMNS
    fields = [column for column in columns if column != "marked_by__name"]
    extra = ("society_id", "done_on", "cancelled_at", "marked_by_id")
    found = {r["id"]: r for r in AssetMaintenance.objects.filter(pk__in=ids).values(*{*fields, *extra})}
    if full:
        shown_names(list(found.values()), ("marked_by",))
    data = money_rows([{name: found[pk][name] for name in columns} for pk in ids], columns, values)
    if not values:
        societies = Society.objects.select_related("organization").in_bulk(
            [row["society_id"] for row in found.values()]
        )
        days = {pk: today(society) for pk, society in societies.items()}
        for pk, shown in zip(ids, data):
            row = found[pk]
            waiting = not (row["done_on"] or row["cancelled_at"])
            shown["isOverdue"] = waiting and row["due_on"] < days[row["society_id"]]
    return data


def _check_due(society, due_on) -> None:
    if not EARLIEST <= due_on <= add_months(today(society), 120):
        raise ValidationError({"due_on": "Give a date from 2000 to ten years ahead"})


def _require_no_open(asset: Asset, title: str, ignore: int | None = None) -> None:
    waiting = AssetMaintenance.objects.filter(
        asset=asset, title__iexact=title, done_on__isnull=True, cancelled_at__isnull=True
    )
    if waiting.exclude(pk=ignore).exists():
        raise Conflict(Constants.asset_job_open)


def _follow(row: AssetMaintenance, due_on) -> None:
    """The next job of a repeating one, unless it is already waiting."""
    waiting = AssetMaintenance.objects.filter(
        asset=row.asset, title__iexact=row.title, done_on__isnull=True, cancelled_at__isnull=True
    )
    if not waiting.exists():
        AssetMaintenance.objects.create(
            society=row.society, asset=row.asset, title=row.title, due_on=due_on,
            every_months=row.every_months, follows=row,
        )


def _work_order(society_id: int, work_order_id: int | None):
    if work_order_id is None:
        return None
    row = WorkOrder.objects.filter(pk=work_order_id, society_id=society_id).first()
    if row is None:
        raise Http404
    return row


def _audit(action: str, row: AssetMaintenance, actor) -> None:
    record_audit(
        action=action, entity=row, actor=actor,
        new_values={"asset_id": row.asset_id, "title": row.title, "due_on": str(row.due_on)},
        organization_id=row.organization_id, society_id=row.society_id,
    )


class MaintenanceView:
    data_get = "Data fetched successfully"
    data_schedule = "Maintenance scheduled"
    data_done = "Marked as done"
    data_cancel = "Maintenance cancelled"
    data_update = "Maintenance updated"
    data_reopen = "Maintenance reopened"

    def overdue_extract(self, params: GetAll, scope: TenantScope):
        """Open jobs past their date on every asset in use, oldest first."""
        full = full_societies(scope)
        late = Q(pk__in=[])
        for society in Society.objects.select_related("organization").filter(
            pk__in=full | recording_societies(scope)
        ):
            late |= Q(society_id=society.pk, due_on__lt=today(society))
        rows = AssetMaintenance.objects.filter(
            late, done_on__isnull=True, cancelled_at__isnull=True, asset__is_active=True
        )
        queryset = apply_list_params(rows.order_by("due_on", "pk"), params, date_field="due_on")
        found, meta = paginate(queryset.values_list("pk", "society_id"), params)
        # Admins and staff see different columns; keep the order of the page.
        shown = {}
        for is_full in (True, False):
            ids = [pk for pk, society_id in found if (society_id in full) is is_full]
            shown.update(zip(ids, _rows(ids, is_full, params.values)))
        data = [shown[pk] for pk, _ in found]
        return success_response(self.data_get, {"data": data, **meta})

    def update_extract(self, changes: dict, scope: TenantScope, actor, asset_id: int, maintenance_id: int):
        """`scope` is narrowed to who may manage."""
        with transaction.atomic():
            row = self._open(scope, asset_id, maintenance_id)
            if "title" in changes:
                _require_no_open(row.asset, changes["title"], ignore=row.pk)
            if "due_on" in changes and changes["due_on"] != row.due_on:
                _check_due(row.society, changes["due_on"])
                row.reminded_at = None
            for name, value in changes.items():
                setattr(row, name, value)
            row.save()
            _audit("asset_maintenance_updated", row, actor)
        return success_response(self.data_update, _rows([row.pk], True)[0])

    def reopen_extract(self, scope: TenantScope, actor, asset_id: int, maintenance_id: int):
        """Takes back a job marked done by mistake, with the one that followed it."""
        with transaction.atomic():
            asset = self._asset(scope, asset_id)
            jobs = AssetMaintenance.objects.select_for_update(of=("self",))
            row = jobs.filter(pk=maintenance_id, asset=asset).first()
            if row is None:
                raise Http404
            if not row.done_on:
                raise Conflict(Constants.asset_job_not_done)
            following = AssetMaintenance.objects.filter(follows=row, cancelled_at__isnull=True)
            if following.filter(done_on__isnull=False).exists():
                raise Conflict(Constants.asset_next_done)
            following.update(cancelled_at=timezone.now(), updated_at=timezone.now())
            _require_no_open(asset, row.title)
            row.done_on = row.marked_by = row.cost = row.reminded_at = None
            row.done_by = ""
            row.asset, row.society = asset, asset.society
            row.save()
            _audit("asset_maintenance_reopened", row, actor)
        return success_response(self.data_reopen, _rows([row.pk], True)[0])

    def get_all_extract(self, params: GetAll, scope: TenantScope, asset_id: int):
        asset = visible_assets(scope).filter(pk=asset_id).first()
        if asset is None:
            raise Http404
        full = asset.society_id in full_societies(scope)
        rows = AssetMaintenance.objects.filter(asset=asset)
        if not full:
            # Staff see what is still to be done.
            rows = rows.filter(done_on__isnull=True, cancelled_at__isnull=True)
        queryset = apply_list_params(rows.order_by("-due_on", "-pk"), params, date_field="due_on")
        found, meta = paginate(queryset.values_list("pk", flat=True), params)
        return success_response(self.data_get, {"data": _rows(found, full, params.values), **meta})

    def schedule_extract(self, params, scope: TenantScope, actor, asset_id: int):
        """`scope` is narrowed to who may manage."""
        with transaction.atomic():
            asset = self._asset(scope, asset_id)
            if not asset.is_active:
                raise Conflict(Constants.asset_inactive)
            _check_due(asset.society, params.due_on)
            _require_no_open(asset, params.title)
            row = AssetMaintenance.objects.create(
                society=asset.society, asset=asset, title=params.title, due_on=params.due_on,
                every_months=params.every_months, note=params.note,
                work_order=_work_order(asset.society_id, params.work_order_id),
            )
            _audit("asset_maintenance_scheduled", row, actor)
        return success_response(self.data_schedule, _rows([row.pk], True)[0], status.HTTP_201_CREATED)

    def done_extract(self, params, scope: TenantScope, actor, asset_id: int, maintenance_id: int):
        """`scope` covers who may manage and who may record."""
        with transaction.atomic():
            row = self._open(scope, asset_id, maintenance_id)
            full = row.society_id in full_societies(scope)
            if not full and (params.cost is not None or params.work_order_id is not None):
                raise PermissionDenied(Constants.asset_admin_only)
            now = today(row.society)
            if not full and row.due_on > now + dt.timedelta(days=30):
                raise Conflict(Constants.asset_job_too_early)
            row.done_on = past_date(row.society, params.done_on, "done_on")
            if not full and row.done_on < now - dt.timedelta(days=7):
                raise ValidationError({"done_on": "At most 7 days back; ask an admin for an earlier date"})
            if row.done_on < EARLIEST:
                raise ValidationError({"done_on": "Give a date from 2000 onwards"})
            name = known_as(row.society_id, [actor.pk])[actor.pk][0]
            row.done_by = params.done_by or name
            row.note = params.note or row.note
            row.cost, row.marked_by = params.cost, actor
            if params.work_order_id is not None:
                row.work_order = _work_order(row.society_id, params.work_order_id)
            row.save()
            _audit("asset_maintenance_done", row, actor)
            if row.every_months:
                _follow(row, add_months(row.done_on, row.every_months))
            if not full:
                publish(
                    "asset_maintenance_done", {"assetId": row.asset_id, "societyId": row.society_id}, [],
                    users=holders_of(row.society_id, Perm.asset_manage),
                    title=f"{row.asset.name}: {row.title}"[:150], body=f"Marked done by {name}",
                )
        return success_response(self.data_done, _rows([row.pk], full)[0])

    def cancel_extract(self, params, scope: TenantScope, actor, asset_id: int, maintenance_id: int):
        with transaction.atomic():
            row = self._open(scope, asset_id, maintenance_id)
            row.cancelled_at = timezone.now()
            row.save(update_fields=["cancelled_at", "updated_at"])
            if row.every_months and not params.stop_series:
                _follow(row, add_months(max(row.due_on, today(row.society)), row.every_months))
            _audit("asset_maintenance_cancelled", row, actor)
        return success_response(self.data_cancel, _rows([row.pk], True)[0])

    @staticmethod
    def _asset(scope: TenantScope, asset_id: int) -> Asset:
        societies = full_societies(scope) | recording_societies(scope)
        asset = (
            Asset.objects.select_for_update(of=("self",))
            .select_related("society__organization")
            .filter(pk=asset_id, society_id__in=societies)
            .first()
        )
        if asset is None:
            raise Http404
        return asset

    def _open(self, scope: TenantScope, asset_id: int, maintenance_id: int) -> AssetMaintenance:
        """A job still to be done, locked so it cannot be marked twice."""
        asset = self._asset(scope, asset_id)
        if not asset.is_active:
            raise Conflict(Constants.asset_inactive)
        row = (
            AssetMaintenance.objects.select_for_update(of=("self",))
            .filter(pk=maintenance_id, asset=asset)
            .first()
        )
        if row is None:
            raise Http404
        if row.done_on or row.cancelled_at:
            raise Conflict(Constants.asset_maintenance_closed)
        row.asset, row.society = asset, asset.society
        return row
