"""Mounted at `api/v1/notifications/`. Devices only; the rest comes with M14."""
from django.urls import path

from smly_apps.notifications.devices import DeviceController

urlpatterns = [path("devices/", DeviceController.collection)]
