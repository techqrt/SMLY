"""Mounted at `api/v1/directory/`."""
from django.urls import path

from smly_apps.directory.controllers import ContactController, DirectoryController

urlpatterns = [
    path("", DirectoryController.directory),
    path("emergency-contacts/", ContactController.collection),
    path("emergency-contacts/<int:contact_id>/", ContactController.detail),
]
