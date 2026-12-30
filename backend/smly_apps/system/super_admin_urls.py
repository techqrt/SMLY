from django.urls import path

from smly_apps.system.controllers.logs import SuperAdminLogController

urlpatterns = [path("audit-logs/", SuperAdminLogController.audit_logs)]
