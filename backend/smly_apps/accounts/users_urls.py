"""Mounted at `api/v1/users/`."""
from django.urls import path

from smly_apps.accounts.controllers.users import UsersController

urlpatterns = [
    path("", UsersController.collection),
    path("<int:user_id>/", UsersController.detail),
]
