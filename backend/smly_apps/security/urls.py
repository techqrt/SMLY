"""Mounted at `api/v1/security/`."""
from django.urls import path

from smly_apps.security.controllers.security import (
    GateController,
    GuardController,
    HandoverController,
    IncidentController,
    OverviewController,
    ShiftController,
)

urlpatterns = [
    path("guards/", GuardController.collection),
    path("guards/<int:guard_id>/", GuardController.detail),
    path("gates/", GateController.collection),
    path("gates/<int:gate_id>/", GateController.detail),
    path("shifts/", ShiftController.collection),
    path("shifts/<int:shift_id>/", ShiftController.detail),
    path("shifts/<int:shift_id>/check-in/", ShiftController.check_in),
    path("shifts/<int:shift_id>/check-out/", ShiftController.check_out),
    path("shifts/<int:shift_id>/photo/", ShiftController.photo),
    path("attendance/", ShiftController.attendance),
    path("incidents/", IncidentController.collection),
    path("incidents/<int:incident_id>/", IncidentController.detail),
    path("incidents/<int:incident_id>/resolve/", IncidentController.resolve),
    path("incidents/<int:incident_id>/photos/", IncidentController.add_photo),
    path("incidents/<int:incident_id>/photos/<int:photo_id>/", IncidentController.photo),
    path("incidents/<int:incident_id>/photos/<int:photo_id>/hide/", IncidentController.hide_photo),
    path("activity-logs/", OverviewController.activity),
    path("handover-reports/", HandoverController.collection),
    path("handover-reports/<int:handover_id>/acknowledge/", HandoverController.acknowledge),
    path("dashboard/", OverviewController.dashboard),
    path("files/<str:token>/", OverviewController.download),
]
