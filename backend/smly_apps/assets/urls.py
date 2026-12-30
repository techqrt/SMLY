"""Mounted at `api/v1/assets/`."""
from django.urls import path

from smly_apps.assets.controllers.assets import AssetController, CategoryController, MaintenanceController

urlpatterns = [
    path("", AssetController.collection),
    path("categories/", CategoryController.collection),
    path("categories/<int:category_id>/", CategoryController.detail),
    path("<int:asset_id>/", AssetController.detail),
    path("<int:asset_id>/maintenance-history/", MaintenanceController.history),
    path("<int:asset_id>/maintenance/", MaintenanceController.schedule),
    path("<int:asset_id>/maintenance/<int:maintenance_id>/done/", MaintenanceController.done),
    path("<int:asset_id>/maintenance/<int:maintenance_id>/cancel/", MaintenanceController.cancel),
]
