from django.urls import path

from smly_apps.reports.controllers.dashboards import SuperAdminDashboardController
from smly_apps.reports.controllers.reports import ConsolidatedReportController

urlpatterns = [
    path("reports/", ConsolidatedReportController.get),
    path("dashboard/", SuperAdminDashboardController.dashboard),
    path("dashboard/financial-summary/", SuperAdminDashboardController.financial_summary),
    path("dashboard/operational-summary/", SuperAdminDashboardController.operational_summary),
    path("societies/<int:society_id>/dashboard/", SuperAdminDashboardController.society_dashboard),
    path("societies/<int:society_id>/financial-summary/", SuperAdminDashboardController.society_financial_summary),
]
