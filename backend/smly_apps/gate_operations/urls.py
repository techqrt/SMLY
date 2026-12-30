"""Mounted at `api/v1/gate-operations/`."""
from django.urls import path

from smly_apps.gate_operations.controllers.gate import (
    DeliveryController,
    MovementController,
    ResidentVehicleController,
    VehicleController,
)

urlpatterns = [
    path("deliveries/", DeliveryController.collection),
    path("deliveries/<int:delivery_id>/", DeliveryController.detail),
    path("deliveries/<int:delivery_id>/check-in/", DeliveryController.check_in),
    path("deliveries/<int:delivery_id>/check-out/", DeliveryController.check_out),
    path("deliveries/<int:delivery_id>/leave-at-gate/", DeliveryController.leave_at_gate),
    path("deliveries/<int:delivery_id>/confirm-received/", DeliveryController.confirm_received),
    path("deliveries/<int:delivery_id>/approve/", DeliveryController.approve),
    path("deliveries/<int:delivery_id>/reject/", DeliveryController.reject),
    path("deliveries/<int:delivery_id>/cancel/", DeliveryController.cancel),
    path("vehicles/", VehicleController.collection),
    path("vehicles/<int:vehicle_id>/", VehicleController.detail),
    path("vehicles/<int:vehicle_id>/check-in/", VehicleController.check_in),
    path("vehicles/<int:vehicle_id>/check-out/", VehicleController.check_out),
    path("vehicles/<int:vehicle_id>/upload-photo/", VehicleController.upload_photo),
    path("vehicles/<int:vehicle_id>/photo/", VehicleController.photo),
    path("vehicles/<int:vehicle_id>/approve/", VehicleController.approve),
    path("vehicles/<int:vehicle_id>/reject/", VehicleController.reject),
    path("vehicles/<int:vehicle_id>/cancel/", VehicleController.cancel),
    path("resident-vehicles/", ResidentVehicleController.collection),
    path("resident-vehicles/<int:resident_vehicle_id>/remove/", ResidentVehicleController.remove),
    path("material-movements/", MovementController.collection),
    path("material-movements/<int:movement_id>/", MovementController.detail),
    path("material-movements/<int:movement_id>/approve/", MovementController.approve),
    path("material-movements/<int:movement_id>/reject/", MovementController.reject),
    path("material-movements/<int:movement_id>/cancel/", MovementController.cancel),
    path("material-movements/<int:movement_id>/moved/", MovementController.moved),
]
