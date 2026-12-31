"""Mounted at `api/v1/notifications/`."""
from django.urls import path

from smly_apps.notifications.controllers import (
    BroadcastController,
    NotificationController,
    TemplateController,
)
from smly_apps.notifications.devices import DeviceController

urlpatterns = [
    path("", NotificationController.collection),
    path("devices/", DeviceController.collection),
    path("preferences/", NotificationController.preferences),
    path("accounts/", NotificationController.accounts),
    path("platform-accounts/", NotificationController.platform_accounts),
    path("accounts/test/", NotificationController.test_account),
    path("platform-accounts/test/", NotificationController.test_platform),
    path("broadcast/", BroadcastController.collection),
    path("broadcast/<int:broadcast_id>/withdraw/", BroadcastController.withdraw),
    path("emergency/", BroadcastController.emergency),
    path("sos/", BroadcastController.sos),
    path("templates/", TemplateController.collection),
    path("templates/<int:template_id>/", TemplateController.detail),
    path("unread-count/", NotificationController.unread_count),
    path("mark-all-read/", NotificationController.mark_all_read),
    path("<int:notification_id>/", NotificationController.detail),
    path("<int:notification_id>/read/", NotificationController.read),
]
