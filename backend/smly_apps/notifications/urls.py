"""Mounted at `api/v1/notifications/`."""
from django.urls import path

from smly_apps.notifications.controllers import NotificationController
from smly_apps.notifications.devices import DeviceController

urlpatterns = [
    path("", NotificationController.collection),
    path("devices/", DeviceController.collection),
    path("preferences/", NotificationController.preferences),
    path("accounts/", NotificationController.accounts),
    path("unread-count/", NotificationController.unread_count),
    path("mark-all-read/", NotificationController.mark_all_read),
    path("<int:notification_id>/", NotificationController.detail),
    path("<int:notification_id>/read/", NotificationController.read),
]
