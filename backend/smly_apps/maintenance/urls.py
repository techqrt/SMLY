from django.urls import path

from smly_apps.maintenance.controllers.maintenance import (
    BillController,
    CategoryController,
    PaymentController,
    PlanController,
    SummaryController,
)

urlpatterns = [
    path("categories/", CategoryController.collection),
    path("categories/<int:category_id>/", CategoryController.detail),
    path("plans/", PlanController.collection),
    path("plans/<int:plan_id>/", PlanController.detail),
    path("bills/", BillController.collection),
    path("bills/generate-monthly/", BillController.generate_monthly),
    path("bills/cancel-month/", BillController.cancel_month),
    path("bills/<int:bill_id>/", BillController.detail),
    path("bills/<int:bill_id>/receipt/", BillController.receipt),
    path("bills/<int:bill_id>/cancel/", BillController.cancel),
    path("bills/<int:bill_id>/payments/", PaymentController.create),
    path("my-bills/", BillController.mine),
    path("my-dues/", BillController.my_dues),
    path("payments/", PaymentController.collection),
    path("payments/<int:payment_id>/", PaymentController.detail),
    path("payments/<int:payment_id>/reverse/", PaymentController.reverse),
    path("payments/<int:payment_id>/receipt/", PaymentController.receipt),
    path("penalties/", BillController.penalties),
    path("penalties/calculate/", BillController.calculate_penalties),
    path("adjustments/", BillController.adjustments),
    path("collection-summary/", SummaryController.collection),
    path("pending-summary/", SummaryController.pending),
    path("monthly-summary/", SummaryController.monthly),
]
