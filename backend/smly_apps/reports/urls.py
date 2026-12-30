from django.urls import path

from smly_apps.reports.controllers.dashboards import MyDashboardController

urlpatterns = [
    path("dashboard/", MyDashboardController.get),
]
