from django.urls import path

from smly_apps.payments.controllers.payment import (
    AccountController,
    CheckoutController,
    RefundController,
    TransactionController,
    WebhookController,
)

urlpatterns = [
    path("account/", AccountController.detail),
    path("initiate/", CheckoutController.initiate),
    path("verify/", CheckoutController.verify),
    path("my-transactions/", CheckoutController.mine),
    path("webhook/razorpay/<str:webhook_ref>/", WebhookController.razorpay),
    path("transactions/", TransactionController.collection),
    path("transactions/<int:transaction_id>/", TransactionController.detail),
    path("transactions/<int:transaction_id>/receipt/", TransactionController.receipt),
    path("transactions/<int:transaction_id>/reconcile/", TransactionController.reconcile),
    path("refunds/", RefundController.collection),
    path("refunds/<int:refund_id>/", RefundController.detail),
]
