"""Mounted at `api/v1/amenities/`."""
from django.urls import path

from smly_apps.amenities.controllers.amenities import AmenityController, BookingController

urlpatterns = [
    path("", AmenityController.collection),
    path("bookings/", BookingController.collection),
    path("my-bookings/", BookingController.mine),
    path("bookings/<int:booking_id>/", BookingController.detail),
    path("bookings/<int:booking_id>/approve/", BookingController.approve),
    path("bookings/<int:booking_id>/reject/", BookingController.reject),
    path("bookings/<int:booking_id>/cancel/", BookingController.cancel),
    path("<int:amenity_id>/", AmenityController.detail),
    path("<int:amenity_id>/availability/", AmenityController.availability),
]
