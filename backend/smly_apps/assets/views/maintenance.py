"""Scheduling upkeep and recording that it was done."""
from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied

from smly.constants import Constants
from smly_apps.assets.access import full_societies, recording_societies, visible_assets
from smly_apps.assets.models import Asset, AssetMaintenance
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.views.common import money_rows
from smly_apps.maintenance.billing import add_months
from smly_apps.organizations.dates import past_date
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
    found = {r["id"]: r for r in AssetMaintenance.objects.filter(pk__in=ids).values(*columns)}
    return money_rows([found[pk] for pk in ids], columns, values)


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
            row.done_on = past_date(row.society, params.done_on, "done_on")
            row.done_by = params.done_by or actor.name
            row.note = params.note or row.note
            row.cost, row.marked_by = params.cost, actor
            if params.work_order_id is not None:
                row.work_order = _work_order(row.society_id, params.work_order_id)
            row.save()
            _audit("asset_maintenance_done", row, actor)
            if row.every_months and row.asset.is_active:
                AssetMaintenance.objects.create(
                    society=row.society, asset=row.asset, title=row.title,
                    due_on=add_months(row.done_on, row.every_months), every_months=row.every_months,
                )
        return success_response(self.data_done, _rows([row.pk], full)[0])

    def cancel_extract(self, scope: TenantScope, actor, asset_id: int, maintenance_id: int):
        with transaction.atomic():
            row = self._open(scope, asset_id, maintenance_id)
            row.cancelled_at = timezone.now()
            row.save(update_fields=["cancelled_at", "updated_at"])
            _audit("asset_maintenance_cancelled", row, actor)
        return success_response(self.data_cancel, _rows([row.pk], True)[0])

    @staticmethod
    def _asset(scope: TenantScope, asset_id: int) -> Asset:
        societies = full_societies(scope) | recording_societies(scope)
        asset = Asset.objects.select_related("society").filter(pk=asset_id, society_id__in=societies).first()
        if asset is None:
            raise Http404
        return asset

    def _open(self, scope: TenantScope, asset_id: int, maintenance_id: int) -> AssetMaintenance:
        """A job still to be done, locked so it cannot be marked twice."""
        asset = self._asset(scope, asset_id)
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
