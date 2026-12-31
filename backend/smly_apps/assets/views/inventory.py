"""Stock. A quantity changes only through a transaction, taken with the item locked."""
import hashlib
import logging
from decimal import Decimal

from django.db import transaction
from django.db.models import BooleanField, Case, F, Value, When
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError

from smly.constants import Constants
from smly_apps.access.holders import holders_of
from smly_apps.access.permission_registry import Perm
from smly_apps.assets.access import full_societies, recording_societies
from smly_apps.assets.models import Asset, InventoryItem, InventoryTransaction
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.names import shown_names
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.views.common import money_rows
from smly_apps.notifications.events import publish
from smly_apps.units.views.common import lock_society
from smly_apps.visitors.views.common import request_digest

logger = logging.getLogger(__name__)

Direction = InventoryTransaction.Direction
COLUMNS = {
    "id": "itemId",
    "society_id": "societyId",
    "name": "name",
    "unit": "unit",
    "quantity": "quantity",
    "minimum_quantity": "minimumQuantity",
    "place": "place",
    "is_active": "isActive",
}
TRANSACTION_COLUMNS = {
    "id": "transactionId",
    "society_id": "societyId",
    "item_id": "itemId",
    "item__name": "itemName",
    "item__unit": "unit",
    "direction": "direction",
    "quantity": "quantity",
    "balance_after": "balanceAfter",
    "note": "note",
    "asset_id": "assetId",
    "recorded_by__name": "recordedBy",
    "is_adjustment": "isAdjustment",
    "created_at": "createdAt",
}
MOST = Decimal("9999999999.99")
"""The largest quantity the column holds."""


def _is_low(item: InventoryItem) -> bool:
    return item.minimum_quantity is not None and item.quantity <= item.minimum_quantity


def _rows(ids: list, values: str = "") -> list:
    found = {r["id"]: r for r in InventoryItem.objects.filter(pk__in=ids).values(*COLUMNS)}
    data = money_rows([found[pk] for pk in ids], COLUMNS, values)
    if not values:
        for pk, row in zip(ids, data):
            minimum = found[pk]["minimum_quantity"]
            row["isLow"] = minimum is not None and found[pk]["quantity"] <= minimum
    return data


def _visible(scope: TenantScope):
    """Staff see only what is still in use."""
    admin = InventoryItem.objects.filter(society_id__in=full_societies(scope))
    return admin | InventoryItem.objects.filter(society_id__in=recording_societies(scope), is_active=True)


def _tell_if_low(item: InventoryItem) -> None:
    """Once while it stays low. A fault here must not undo the stock record."""
    if not _is_low(item):
        if item.low_told_at:
            item.low_told_at = None
            item.save(update_fields=["low_told_at", "updated_at"])
        return
    if item.low_told_at:
        return
    try:
        with transaction.atomic():
            publish(
                "asset_stock_low", {"itemId": item.pk, "societyId": item.society_id}, [],
                users=holders_of(item.society_id, Perm.asset_manage),
                title=f"Low stock: {item.name}"[:150], body=f"{item.quantity:.2f} {item.unit} left",
                strict=True,
            )
            item.low_told_at = timezone.now()
            item.save(update_fields=["low_told_at", "updated_at"])
    except Exception:
        # Not marked as told, so the next change tries again.
        item.low_told_at = None
        logger.exception("Could not tell of low stock for item %s", item.pk)


def _audit(action: str, item: InventoryItem, actor, old: dict | None = None, new: dict | None = None) -> None:
    record_audit(
        action=action, entity=item, actor=actor, old_values=old, new_values=new,
        organization_id=item.organization_id, society_id=item.society_id,
    )


class InventoryView:
    data_get = "Data fetched successfully"
    data_create = "Item added"
    data_update = "Item updated successfully"
    data_in = "Stock received"
    data_out = "Stock issued"
    data_adjust = "Stock corrected"
    data_repeat = "This was already recorded"

    def get_all_extract(self, params: GetAll, scope: TenantScope):
        low = Case(
            When(minimum_quantity__isnull=False, quantity__lte=F("minimum_quantity"), then=Value(True)),
            default=Value(False), output_field=BooleanField(),
        )
        queryset = apply_list_params(
            _visible(scope).annotate(is_low=low).order_by("name", "pk"), params, search_fields=("name", "place")
        )
        found, meta = paginate(queryset.values_list("pk", flat=True), params)
        return success_response(self.data_get, {"data": _rows(found, params.values), **meta})

    def get_extract(self, scope: TenantScope, item_id: int):
        if not _visible(scope).filter(pk=item_id).exists():
            raise Http404
        return success_response(self.data_get, _rows([item_id])[0])

    def create_extract(self, params, scope: TenantScope, actor):
        """`scope` is narrowed to who may manage. Stock arrives by stock-in."""
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            item = InventoryItem.objects.create(society=society, **params.values)
            _audit("inventory_item_added", item, actor, new={"name": item.name})
            item.refresh_from_db()
            _tell_if_low(item)
        return success_response(self.data_create, _rows([item.pk])[0], status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, item_id: int):
        with transaction.atomic():
            item = self._locked(scope.society_ids, item_id)
            old = {name: getattr(item, name) for name, value in changes.items() if getattr(item, name) != value}
            if "unit" in old and InventoryTransaction.objects.filter(item=item).exists():
                raise Conflict(Constants.inventory_unit_used)
            if old:
                for name in old:
                    setattr(item, name, changes[name])
                item.save(update_fields=[*old, "updated_at"])
                _audit(
                    "inventory_item_updated", item, actor,
                    old={name: str(value) for name, value in old.items()},
                    new={name: str(changes[name]) for name in old},
                )
                if "minimum_quantity" in old:
                    _tell_if_low(item)
        return success_response(self.data_update, _rows([item.pk])[0])

    def move_extract(self, params, key: str, scope: TenantScope, actor, item_id: int, direction: str):
        """`scope` is narrowed to who may receive, or to who may issue."""
        if not key:
            raise ValidationError({"Idempotency-Key": "Send this header, at most 80 characters"})
        societies = full_societies(scope) | recording_societies(scope)
        asked = f"{item_id}:{direction}:{request_digest(key, params)}"
        digest = hashlib.sha256(asked.encode()).hexdigest()
        with transaction.atomic():
            item = self._locked(societies, item_id)
            earlier = InventoryTransaction.objects.filter(society=item.society, idempotency_key=key).first()
            if earlier:
                if earlier.request_hash != digest or earlier.recorded_by_id != actor.pk:
                    raise Conflict(Constants.request_key_reused)
                return success_response(self.data_repeat, _rows([item.pk])[0])
            if not item.is_active:
                raise Conflict(Constants.inventory_inactive)
            asset = None
            if params.asset_id is not None:
                asset = Asset.objects.filter(pk=params.asset_id, society_id=item.society_id).first()
                if asset is None:
                    raise Http404
                if not asset.is_active:
                    raise Conflict(Constants.asset_inactive)
            if item.society_id not in full_societies(scope) and not (asset or params.note):
                raise ValidationError({"note": "Say what it was used for, or name the asset"})
            change = params.quantity if direction == Direction.IN else -params.quantity
            self._record(
                item, change, actor, note=params.note, asset=asset, idempotency_key=key, request_hash=digest
            )
        message = self.data_in if direction == Direction.IN else self.data_out
        return success_response(message, _rows([item.pk])[0], status.HTTP_201_CREATED)

    def adjust_extract(self, params, scope: TenantScope, actor, item_id: int):
        """A stock count: the quantity found replaces the recorded one. `scope` is who may manage."""
        with transaction.atomic():
            item = self._locked(scope.society_ids, item_id)
            if not item.is_active:
                raise Conflict(Constants.inventory_inactive)
            change = params.quantity - item.quantity
            if not change:
                raise Conflict(Constants.inventory_no_change)
            self._record(item, change, actor, note=params.note, is_adjustment=True)
        return success_response(self.data_adjust, _rows([item.pk])[0], status.HTTP_201_CREATED)

    @staticmethod
    def _record(item: InventoryItem, change: Decimal, actor, **fields) -> None:
        """One transaction on a locked item."""
        if item.quantity + change < 0:
            raise Conflict(Constants.inventory_not_enough)
        if item.quantity + change > MOST:
            raise Conflict(Constants.inventory_too_much)
        item.quantity += change
        item.save(update_fields=["quantity", "updated_at"])
        direction = Direction.IN if change > 0 else Direction.OUT
        row = InventoryTransaction.objects.create(
            society=item.society, item=item, direction=direction, quantity=abs(change),
            balance_after=item.quantity, recorded_by=actor, **fields,
        )
        _audit(
            f"inventory_stock_{'adjust' if row.is_adjustment else direction}", item, actor,
            new={"quantity": str(row.quantity), "balance": str(item.quantity), "transaction": row.pk},
        )
        _tell_if_low(item)

    def transactions_extract(self, params: GetAll, scope: TenantScope):
        queryset = apply_list_params(
            InventoryTransaction.objects.filter(society_id__in=full_societies(scope)).order_by(
                "-created_at", "-pk"
            ),
            params, search_fields=("item__name", "note"),
        )
        fields = [column for column in TRANSACTION_COLUMNS if column != "recorded_by__name"]
        found, meta = paginate(queryset.values(*fields, "recorded_by_id"), params)
        rows = list(found)
        shown_names(rows, ("recorded_by",))
        data = money_rows(rows, TRANSACTION_COLUMNS, params.values)
        return success_response(self.data_get, {"data": data, **meta})

    @staticmethod
    def _locked(society_ids, item_id: int) -> InventoryItem:
        item = (
            InventoryItem.objects.select_for_update(of=("self",))
            .select_related("society")
            .filter(pk=item_id, society_id__in=society_ids)
            .first()
        )
        if item is None:
            raise Http404
        return item
