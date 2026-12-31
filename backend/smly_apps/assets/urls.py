"""Mounted at `api/v1/assets/`."""
from django.urls import path

from smly_apps.assets.controllers.assets import (
    AssetController,
    CategoryController,
    InventoryController,
    MaintenanceController,
)

urlpatterns = [
    path("", AssetController.collection),
    path("categories/", CategoryController.collection),
    path("categories/<int:category_id>/", CategoryController.detail),
    path("inventory/", InventoryController.collection),
    path("inventory/transactions/", InventoryController.transactions),
    path("inventory/<int:item_id>/", InventoryController.detail),
    path("inventory/<int:item_id>/stock-in/", InventoryController.stock_in),
    path("inventory/<int:item_id>/stock-out/", InventoryController.stock_out),
    path("inventory/<int:item_id>/adjust/", InventoryController.adjust),
    path("maintenance/overdue/", MaintenanceController.overdue),
    path("<int:asset_id>/", AssetController.detail),
    path("<int:asset_id>/maintenance-history/", MaintenanceController.history),
    path("<int:asset_id>/maintenance/", MaintenanceController.schedule),
    path("<int:asset_id>/maintenance/<int:maintenance_id>/", MaintenanceController.detail),
    path("<int:asset_id>/maintenance/<int:maintenance_id>/done/", MaintenanceController.done),
    path("<int:asset_id>/maintenance/<int:maintenance_id>/reopen/", MaintenanceController.reopen),
    path("<int:asset_id>/maintenance/<int:maintenance_id>/cancel/", MaintenanceController.cancel),
]
