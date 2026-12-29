"""Mounted at `api/v1/societies/`."""
from django.urls import path

from smly_apps.staff.controllers.staff import StaffController

urlpatterns = [path("<int:society_id>/staff/", StaffController.of_society)]
