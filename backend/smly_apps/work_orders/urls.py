"""Mounted at `api/v1/work-orders/`."""
from django.urls import path

from smly_apps.work_orders.controllers.orders import WorkOrderController

urlpatterns = [
    path("", WorkOrderController.collection),
    path("my-assignments/", WorkOrderController.my_assignments),
    path("<int:order_id>/", WorkOrderController.detail),
    path("<int:order_id>/history/", WorkOrderController.history),
    path("<int:order_id>/expenses/", WorkOrderController.expenses),
    path("<int:order_id>/approve/", WorkOrderController.approve),
    path("<int:order_id>/reject/", WorkOrderController.reject),
    path("<int:order_id>/assign/", WorkOrderController.assign),
    path("<int:order_id>/start/", WorkOrderController.start),
    path("<int:order_id>/complete/", WorkOrderController.complete),
    path("<int:order_id>/confirm/", WorkOrderController.confirm),
    path("<int:order_id>/send-back/", WorkOrderController.send_back),
]
