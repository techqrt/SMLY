"""Mounted at `api/v1/complaints/`."""
from django.urls import path

from smly_apps.complaints.controllers.complaints import (
    CategoryController,
    ComplaintController,
    FileController,
)

urlpatterns = [
    path("", ComplaintController.collection),
    path("categories/", CategoryController.collection),
    path("categories/<int:category_id>/", CategoryController.detail),
    path("my-complaints/", ComplaintController.mine),
    path("my-assignments/", ComplaintController.my_assignments),
    path("complaint-files/<str:token>/", FileController.download),
    path("<int:complaint_id>/", ComplaintController.detail),
    path("<int:complaint_id>/history/", ComplaintController.history),
    path("<int:complaint_id>/upload-file/", FileController.upload),
    path("<int:complaint_id>/files/<int:file_id>/", FileController.link),
    path("<int:complaint_id>/assign/", ComplaintController.assign),
    path("<int:complaint_id>/reject/", ComplaintController.reject),
    path("<int:complaint_id>/start/", ComplaintController.start),
    path("<int:complaint_id>/complete/", ComplaintController.complete),
    path("<int:complaint_id>/confirm/", ComplaintController.confirm),
    path("<int:complaint_id>/send-back/", ComplaintController.send_back),
    path("<int:complaint_id>/reopen/", ComplaintController.reopen),
    path("<int:complaint_id>/feedback/", ComplaintController.feedback),
    path("<int:complaint_id>/hide/", ComplaintController.hide),
    path("<int:complaint_id>/unhide/", ComplaintController.unhide),
]
