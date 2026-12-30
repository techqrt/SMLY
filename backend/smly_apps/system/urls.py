"""Mounted at `api/v1/system/`, beside the roles and permissions of `access`."""
from django.urls import path

from smly_apps.organizations.controllers.organization import OrganizationController
from smly_apps.system.controllers.backup import BackupController
from smly_apps.system.controllers.logs import LogController

urlpatterns = [
    path("audit-logs/", LogController.audit_logs),
    path("audit-logs/<int:log_id>/", LogController.audit_log),
    path("activity-logs/", LogController.activity_logs),
    path("backup-status/", BackupController.status),
    # The organization's settings, the same ones as `super-admin/settings/`.
    path("settings/", OrganizationController.settings),
]
