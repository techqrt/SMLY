"""Mounted at `api/v1/service-providers/`."""
from django.urls import path

from smly_apps.service_providers.controllers.bookings import (
    BookingController,
    InvoiceController,
    ReviewController,
)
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
    path("<int:provider_id>/reviews/", ReviewController.of_provider),
    path("<int:provider_id>/assignments/", BookingController.assignments),
    path("my-assignments/", BookingController.my_assignments),
    path("reviews/<int:review_id>/hide/", ReviewController.hide),
    path("reviews/<int:review_id>/unhide/", ReviewController.unhide),
    path("bookings/", BookingController.collection),
    path("bookings/<int:booking_id>/", BookingController.detail),
    path("bookings/<int:booking_id>/accept/", BookingController.accept),
    path("bookings/<int:booking_id>/decline/", BookingController.decline),
    path("bookings/<int:booking_id>/complete/", BookingController.complete),
    path("bookings/<int:booking_id>/cancel/", BookingController.cancel),
    path("bookings/<int:booking_id>/record-payment/", BookingController.record_payment),
    path("bookings/<int:booking_id>/review/", BookingController.review),
    path("invoices/", InvoiceController.collection),
    path("invoices/<int:invoice_id>/", InvoiceController.detail),
    path("invoices/<int:invoice_id>/upload-file/", InvoiceController.upload_file),
    path("invoices/<int:invoice_id>/file/", InvoiceController.file_link),
    path("invoices/<int:invoice_id>/cancel/", InvoiceController.cancel),
    path("invoices/<int:invoice_id>/create-expense/", InvoiceController.create_expense),
    path("invoice-files/<str:token>/", InvoiceController.download),
]
