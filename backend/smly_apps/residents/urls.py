"""Mounted at `api/v1/users/`."""
from django.urls import path

from smly_apps.residents.controllers.family import FamilyController
from smly_apps.residents.controllers.resident import ResidentController

urlpatterns = [
    path("residents/", ResidentController.collection),
    path("residents/<int:resident_id>/", ResidentController.detail),
    path("residents/<int:resident_id>/assign-flat/", ResidentController.assign_flat),
    path("residents/<int:resident_id>/transfer-flat/", ResidentController.transfer_flat),
    path("residents/<int:resident_id>/leave-flat/", ResidentController.leave_flat),
    path("residents/<int:resident_id>/family-members/", FamilyController.collection),
    path("family-members/<int:occupancy_id>/", FamilyController.detail),
]
