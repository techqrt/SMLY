from django.urls import path

from smly_apps.payments.controllers.payment import ReconciliationController

urlpatterns = [
    path("", ReconciliationController.collection),
    path("run/", ReconciliationController.run),
]
