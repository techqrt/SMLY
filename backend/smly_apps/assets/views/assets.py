from django.db import transaction
from django.http import Http404
from rest_framework import status

from smly.constants import Constants
from smly_apps.assets.access import full_societies, visible_assets
from smly_apps.assets.models import Asset, AssetCategory
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.views.common import money_rows
from smly_apps.units.views.common import lock_society

COLUMNS = {
    "id": "assetId",
    "society_id": "societyId",
    "category_id": "categoryId",
    "category__name": "categoryName",
    "name": "name",
    "place": "place",
    "serial_number": "serialNumber",
    "is_active": "isActive",
}
# Purchase details are the admins' business.
STAFF_COLUMNS = {
    **COLUMNS,
    "bought_on": "boughtOn",
    "cost": "cost",
    "warranty_until": "warrantyUntil",
    "notes": "notes",
}


def asset_rows(ids: list, scope: TenantScope, values: str = "") -> list:
    full = full_societies(scope)
    found = {r["id"]: r for r in Asset.objects.filter(pk__in=ids).values(*STAFF_COLUMNS)}
    result = []
    for pk in ids:
        row = found[pk]
        columns = STAFF_COLUMNS if row["society_id"] in full else COLUMNS
        result.append(money_rows([{name: row[name] for name in columns}], columns, values)[0])
    return result


def _category(society_id: int, category_id: int) -> None:
    row = AssetCategory.objects.filter(pk=category_id, society_id=society_id).first()
    if row is None:
        raise Http404
    if not row.is_active:
        raise Conflict(Constants.asset_category_inactive)


def _audit(action: str, asset: Asset, actor, old: dict | None = None, new: dict | None = None) -> None:
    record_audit(
        action=action, entity=asset, actor=actor, old_values=old, new_values=new,
        organization_id=asset.organization_id, society_id=asset.society_id,
    )


class AssetView:
    data_get = "Data fetched successfully"
    data_create = "Asset registered"
    data_update = "Asset updated successfully"
    data_delete = "Asset deactivated successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope):
        queryset = apply_list_params(
            visible_assets(scope).order_by("name", "pk"), params,
            search_fields=("name", "place", "serial_number"),
        )
        found, meta = paginate(queryset.values_list("pk", flat=True), params)
        return success_response(self.data_get, {"data": asset_rows(found, scope, params.values), **meta})

    def get_extract(self, scope: TenantScope, asset_id: int):
        if not visible_assets(scope).filter(pk=asset_id).exists():
            raise Http404
        return success_response(self.data_get, asset_rows([asset_id], scope)[0])

    def create_extract(self, params, scope: TenantScope, actor):
        """`scope` is narrowed to who may manage."""
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            _category(society.pk, params.values["category_id"])
            asset = Asset.objects.create(society=society, **params.values)
            _audit("asset_registered", asset, actor, new={"name": asset.name})
        return success_response(self.data_create, asset_rows([asset.pk], scope)[0], status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, asset_id: int, message: str = ""):
        with transaction.atomic():
            asset = Asset.objects.select_for_update().filter(pk=asset_id, society_id__in=scope.society_ids).first()
            if asset is None:
                raise Http404
            old = {name: getattr(asset, name) for name, value in changes.items() if getattr(asset, name) != value}
            if old:
                if "category_id" in old:
                    _category(asset.society_id, changes["category_id"])
                for name in old:
                    setattr(asset, name, changes[name])
                asset.save(update_fields=[*old, "updated_at"])
                _audit(
                    "asset_updated", asset, actor,
                    old={name: str(value) for name, value in old.items()},
                    new={name: str(changes[name]) for name in old},
                )
        return success_response(message or self.data_update, asset_rows([asset.pk], scope)[0])
