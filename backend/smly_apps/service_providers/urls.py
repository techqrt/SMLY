"""Mounted at `api/v1/service-providers/`."""
from django.urls import path

from smly_apps.service_providers.controllers.providers import (
    CategoryController,
    ProviderController,
    ServiceController,
)

urlpatterns = [
    path("", ProviderController.collection),
    path("categories/", CategoryController.collection),
    path("categories/<int:category_id>/", CategoryController.detail),
    path("<int:provider_id>/", ProviderController.detail),
    path("<int:provider_id>/services/", ServiceController.collection),
    path("services/<int:service_id>/", ServiceController.detail),
]
