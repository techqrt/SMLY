from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.assets.serializers.request import assets as request_of
from smly_apps.assets.serializers.response import schema
from smly_apps.assets.views.assets import AssetView
from smly_apps.assets.views.categories import CategoryView
from smly_apps.assets.views.inventory import InventoryView
from smly_apps.assets.views.maintenance import MaintenanceView
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of

TAGS = ["assets"]
CanRead = has_permission(Perm.asset_view, Perm.asset_manage, Perm.asset_record)
CanManage = has_permission(Perm.asset_manage)
CanRecord = has_permission(Perm.asset_manage, Perm.asset_record)

CATEGORY_SORT = {"name": "name"}
CATEGORY_FILTERS = {"societyId": "society_id__exact", "isActive": "is_active__exact"}
CategoryList = get_all_serializer("AssetCategoryListSerializer", CATEGORY_SORT, CATEGORY_FILTERS)
SORT = {"name": "name"}
FILTERS = {
    "societyId": "society_id__exact", "categoryId": "category_id__exact", "isActive": "is_active__exact",
}
AssetList = get_all_serializer("AssetListSerializer", SORT, FILTERS)
HistoryList = get_all_serializer("AssetMaintenanceListSerializer")
OVERDUE_FILTERS = {"societyId": "society_id__exact", "assetId": "asset_id__exact"}
OverdueList = get_all_serializer("AssetOverdueListSerializer", {}, OVERDUE_FILTERS)

CategoryResponse = envelope("AssetCategory", schema.AssetCategoryData())
CategoryListResponse = envelope("AssetCategoryList", page_of("AssetCategory", schema.AssetCategoryData))
AssetResponse = envelope("Asset", schema.AssetData())
AssetListResponse = envelope("AssetList", page_of("Asset", schema.AssetData))
MaintenanceResponse = envelope("AssetMaintenance", schema.AssetMaintenanceData())
MaintenanceListResponse = envelope(
    "AssetMaintenanceList", page_of("AssetMaintenance", schema.AssetMaintenanceData)
)


def _list_schema(operation_id: str, sort: dict, filters: dict, response):
    return extend_schema(
        methods=["GET"], operation_id=operation_id,
        parameters=SwaggerPage.get_all_parameters(tuple(sort), tuple(filters)), responses=response, tags=TAGS,
    )


def _write(request, response, status_code: int = 200, method: str = "POST"):
    return extend_schema(
        methods=[method], request=request,
        responses=SwaggerPage.response(response=response, status_code=status_code), tags=TAGS,
    )


@SerializerValidations(serializer=CategoryList).validate
def _categories(request: Request) -> Response:
    return CategoryView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=request_of.CreateAssetCategorySerializer).validate
def _create_category(request: Request) -> Response:
    return CategoryView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.UpdateAssetCategorySerializer).validate
def _update_category(request: Request, category_id: int) -> Response:
    return CategoryView().update_extract(request.params.changes, request.scope, request.user, category_id)


@SerializerValidations(serializer=AssetList).validate
def _assets(request: Request) -> Response:
    return AssetView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=request_of.CreateAssetSerializer).validate
def _create(request: Request) -> Response:
    return AssetView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.UpdateAssetSerializer).validate
def _update(request: Request, asset_id: int) -> Response:
    return AssetView().update_extract(request.params.changes, request.scope, request.user, asset_id)


@SerializerValidations(serializer=HistoryList).validate
def _history(request: Request, asset_id: int) -> Response:
    return MaintenanceView().get_all_extract(request.params, request.scope, asset_id)


@SerializerValidations(serializer=request_of.ScheduleMaintenanceSerializer).validate
def _schedule(request: Request, asset_id: int) -> Response:
    return MaintenanceView().schedule_extract(request.params, request.scope, request.user, asset_id)


@SerializerValidations(serializer=request_of.MaintenanceDoneSerializer).validate
def _done(request: Request, asset_id: int, maintenance_id: int) -> Response:
    return MaintenanceView().done_extract(
        request.params, request.scope, request.user, asset_id, maintenance_id
    )


@SerializerValidations(serializer=OverdueList).validate
def _overdue(request: Request) -> Response:
    return MaintenanceView().overdue_extract(request.params, request.scope)


@SerializerValidations(serializer=request_of.UpdateMaintenanceSerializer).validate
def _update_job(request: Request, asset_id: int, maintenance_id: int) -> Response:
    return MaintenanceView().update_extract(
        request.params.changes, request.scope, request.user, asset_id, maintenance_id
    )


@SerializerValidations(serializer=request_of.CancelMaintenanceSerializer).validate
def _cancel_job(request: Request, asset_id: int, maintenance_id: int) -> Response:
    return MaintenanceView().cancel_extract(
        request.params, request.scope, request.user, asset_id, maintenance_id
    )


class CategoryController:
    @_list_schema("asset_categories_list", CATEGORY_SORT, CATEGORY_FILTERS, CategoryListResponse)
    @_write(request_of.CreateAssetCategorySerializer, CategoryResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanRead, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create_category(request) if request.method == "POST" else _categories(request)

    @_write(request_of.UpdateAssetCategorySerializer, CategoryResponse, method="PATCH")
    @api_view(["PATCH"])
    @permission_classes([CanManage])
    def detail(request: Request, category_id: int) -> Response:
        return _update_category(request, category_id=category_id)


class AssetController:
    @_list_schema("assets_list", SORT, FILTERS, AssetListResponse)
    @_write(request_of.CreateAssetSerializer, AssetResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanRead, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create(request) if request.method == "POST" else _assets(request)

    @extend_schema(methods=["GET"], responses=AssetResponse, tags=TAGS)
    @_write(request_of.UpdateAssetSerializer, AssetResponse, method="PATCH")
    @extend_schema(
        methods=["DELETE"], responses=AssetResponse, tags=TAGS,
        parameters=[OpenApiParameter("confirm", OpenApiTypes.BOOL)],
    )
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([by_method(GET=CanRead, PATCH=CanManage, DELETE=CanManage)])
    def detail(request: Request, asset_id: int) -> Response:
        if request.method == "PATCH":
            return _update(request, asset_id=asset_id)
        view = AssetView()
        if request.method == "DELETE":
            changes = {"is_active": False, "confirm": request.query_params.get("confirm") == "true"}
            return view.update_extract(changes, request.scope, request.user, asset_id, view.data_delete)
        return view.get_extract(request.scope, asset_id)


class MaintenanceController:
    @_list_schema("assets_maintenance_history", {}, {}, MaintenanceListResponse)
    @api_view(["GET"])
    @permission_classes([CanRead])
    def history(request: Request, asset_id: int) -> Response:
        return _history(request, asset_id=asset_id)

    @_write(request_of.ScheduleMaintenanceSerializer, MaintenanceResponse, 201)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def schedule(request: Request, asset_id: int) -> Response:
        return _schedule(request, asset_id=asset_id)

    @_write(request_of.MaintenanceDoneSerializer, MaintenanceResponse)
    @api_view(["POST"])
    @permission_classes([CanRecord])
    def done(request: Request, asset_id: int, maintenance_id: int) -> Response:
        return _done(request, asset_id=asset_id, maintenance_id=maintenance_id)

    @_write(request_of.CancelMaintenanceSerializer, MaintenanceResponse)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def cancel(request: Request, asset_id: int, maintenance_id: int) -> Response:
        return _cancel_job(request, asset_id=asset_id, maintenance_id=maintenance_id)

    @_write(request_of.UpdateMaintenanceSerializer, MaintenanceResponse, method="PATCH")
    @api_view(["PATCH"])
    @permission_classes([CanManage])
    def detail(request: Request, asset_id: int, maintenance_id: int) -> Response:
        return _update_job(request, asset_id=asset_id, maintenance_id=maintenance_id)

    @extend_schema(request=None, responses=MaintenanceResponse, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def reopen(request: Request, asset_id: int, maintenance_id: int) -> Response:
        return MaintenanceView().reopen_extract(request.scope, request.user, asset_id, maintenance_id)

    @_list_schema("assets_maintenance_overdue", {}, OVERDUE_FILTERS, MaintenanceListResponse)
    @api_view(["GET"])
    @permission_classes([CanRead])
    def overdue(request: Request) -> Response:
        return _overdue(request)


ITEM_SORT = {"name": "name", "quantity": "quantity"}
ITEM_FILTERS = {"societyId": "society_id__exact", "isActive": "is_active__exact", "isLow": "is_low__exact"}
ItemList = get_all_serializer("InventoryItemListSerializer", ITEM_SORT, ITEM_FILTERS)
TRANSACTION_FILTERS = {
    "societyId": "society_id__exact", "itemId": "item_id__exact", "assetId": "asset_id__exact",
    "direction": "direction__iexact",
}
TransactionList = get_all_serializer("InventoryTransactionListSerializer", {}, TRANSACTION_FILTERS)

ItemResponse = envelope("InventoryItem", schema.InventoryItemData())
ItemListResponse = envelope("InventoryItemList", page_of("InventoryItem", schema.InventoryItemData))
TransactionListResponse = envelope(
    "InventoryTransactionList", page_of("InventoryTransaction", schema.InventoryTransactionData)
)


@SerializerValidations(serializer=ItemList).validate
def _items(request: Request) -> Response:
    return InventoryView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=request_of.CreateInventoryItemSerializer).validate
def _create_item(request: Request) -> Response:
    return InventoryView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.UpdateInventoryItemSerializer).validate
def _update_item(request: Request, item_id: int) -> Response:
    return InventoryView().update_extract(request.params.changes, request.scope, request.user, item_id)


@SerializerValidations(serializer=TransactionList).validate
def _transactions(request: Request) -> Response:
    return InventoryView().transactions_extract(request.params, request.scope)


@SerializerValidations(serializer=request_of.AdjustStockSerializer).validate
def _adjust(request: Request, item_id: int) -> Response:
    return InventoryView().adjust_extract(request.params, request.scope, request.user, item_id)


def _stock(direction: str, permission: type):
    @SerializerValidations(serializer=request_of.StockSerializer).validate
    def call(request: Request, item_id: int) -> Response:
        key = request.headers.get("Idempotency-Key", "")
        return InventoryView().move_extract(
            request.params, key, request.scope, request.user, item_id, direction
        )

    @api_view(["POST"])
    @permission_classes([permission])
    def view(request: Request, item_id: int) -> Response:
        return call(request, item_id=item_id)

    described = extend_schema(
        methods=["POST"], request=request_of.StockSerializer, tags=TAGS,
        parameters=[OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER, required=True)],
        responses=SwaggerPage.response(response=ItemResponse, status_code=201),
    )
    return described(view)


class InventoryController:
    @_list_schema("inventory_items_list", ITEM_SORT, ITEM_FILTERS, ItemListResponse)
    @_write(request_of.CreateInventoryItemSerializer, ItemResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanRead, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create_item(request) if request.method == "POST" else _items(request)

    @extend_schema(methods=["GET"], responses=ItemResponse, tags=TAGS)
    @_write(request_of.UpdateInventoryItemSerializer, ItemResponse, method="PATCH")
    @api_view(["GET", "PATCH"])
    @permission_classes([by_method(GET=CanRead, PATCH=CanManage)])
    def detail(request: Request, item_id: int) -> Response:
        if request.method == "PATCH":
            return _update_item(request, item_id=item_id)
        return InventoryView().get_extract(request.scope, item_id)

    @_list_schema("inventory_transactions_list", {}, TRANSACTION_FILTERS, TransactionListResponse)
    @api_view(["GET"])
    @permission_classes([has_permission(Perm.asset_view, Perm.asset_manage)])
    def transactions(request: Request) -> Response:
        return _transactions(request)

    @_write(request_of.AdjustStockSerializer, ItemResponse, 201)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def adjust(request: Request, item_id: int) -> Response:
        return _adjust(request, item_id=item_id)

    stock_in = _stock("in", CanManage)
    stock_out = _stock("out", CanRecord)
