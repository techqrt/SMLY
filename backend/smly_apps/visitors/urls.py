"""Mounted at `api/v1/visitors/`."""
from django.urls import path

from smly_apps.archive.controllers import ArchiveController
from smly_apps.visitors.controllers.visitors import (
    VisitController,
    VisitFileController,
    VisitInvitationController,
)

urlpatterns = [
    path("", VisitController.collection),
    path("my-visitors/", VisitController.mine),
    path("pending-approvals/", VisitController.pending),
    path("active/", VisitController.active),
    path("statistics/", VisitController.statistics),
    path("extract-details/", VisitController.extract_details),
    path("archive/", ArchiveController.collection),
    path("archive/<int:record_id>/files/<int:index>/", ArchiveController.file),
    path("verify-code/", VisitInvitationController.verify),
    path("pre-approvals/", VisitInvitationController.collection),
    path("pre-approvals/<int:invitation_id>/", VisitInvitationController.detail),
    path("pre-approvals/<int:invitation_id>/revoke/", VisitInvitationController.revoke),
    path("files/<str:token>/", VisitFileController.download),
    path("<int:visit_id>/", VisitController.detail),
    path("<int:visit_id>/history/", VisitController.history),
    path("<int:visit_id>/approve/", VisitController.approve),
    path("<int:visit_id>/reject/", VisitController.reject),
    path("<int:visit_id>/check-in/", VisitController.check_in),
    path("<int:visit_id>/check-out/", VisitController.check_out),
    path("<int:visit_id>/upload-photo/", VisitFileController.upload_photo),
    path("<int:visit_id>/upload-document/", VisitFileController.upload_document),
    path("<int:visit_id>/photo/", VisitFileController.photo),
    path("<int:visit_id>/documents/<int:document_id>/", VisitFileController.document),
    path("<int:visit_id>/photo/hide/", VisitFileController.hide_photo),
    path("<int:visit_id>/documents/<int:document_id>/hide/", VisitFileController.hide_document),
]
