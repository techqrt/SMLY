"""Occupancy paths that belong under `api/v1/units/`."""
from django.urls import path

from smly_apps.residents.controllers.flat import FlatOccupancyController

urlpatterns = [
    path("flats/<int:flat_id>/residents/", FlatOccupancyController.residents),
    path("flats/<int:flat_id>/history/", FlatOccupancyController.history),
    path("occupancy-summary/", FlatOccupancyController.summary),
]
