"""Mounted at `api/v1/users/`."""
from django.urls import path

from smly_apps.staff.controllers.staff import StaffController

urlpatterns = [
    path("staff/", StaffController.collection),
    path("staff/<int:staff_id>/", StaffController.detail),
]
