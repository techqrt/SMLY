from django.urls import path

from smly_apps.reports.controllers.dashboards import SocietyDashboardController

urlpatterns = [
    path("<int:society_id>/dashboard/", SocietyDashboardController.dashboard),
    path("<int:society_id>/statistics/", SocietyDashboardController.statistics),
]
