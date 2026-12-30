from django.urls import path

from smly_apps.reports.controllers.dashboards import MyDashboardController
from smly_apps.reports.controllers.reports import export_views, report_views

urlpatterns = [
    path("dashboard/", MyDashboardController.get),
    *(path(f"{name}/", view) for name, view in report_views.items()),
    *(path(f"export/{kind}/", view) for kind, view in export_views.items()),
]
