"""Mounted at `api/v1/parking/`."""
from django.urls import path

from smly_apps.parking.controllers.parking import AllocationController, SlotController, VehicleController

urlpatterns = [
    path("slots/", SlotController.collection),
    path("slots/<int:slot_id>/", SlotController.detail),
    path("allocations/", AllocationController.collection),
    path("allocations/<int:allocation_id>/", AllocationController.detail),
    path("vehicles/", VehicleController.collection),
    path("vehicles/<int:vehicle_id>/", VehicleController.detail),
]
