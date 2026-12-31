"""Mounted at `api/v1/attendance/`."""
from django.urls import path

from smly_apps.attendance.controllers import (
    StaffAttendanceController,
    WorkerController,
    WorkerPhotoController,
)

urlpatterns = [
    path("staff/", StaffAttendanceController.collection),
    path("staff/roster/", StaffAttendanceController.roster),
    path("staff/<int:attendance_id>/", StaffAttendanceController.detail),
    path("staff/<int:attendance_id>/check-out/", StaffAttendanceController.check_out),
    path("workers/", WorkerController.collection),
    path("workers/<int:worker_id>/", WorkerController.detail),
    path("workers/<int:worker_id>/block/", WorkerController.block),
    path("workers/<int:worker_id>/unblock/", WorkerController.unblock),
    path("workers/<int:worker_id>/check-in/", WorkerController.check_in),
    path("workers/<int:worker_id>/check-out/", WorkerController.check_out),
    path("workers/<int:worker_id>/history/", WorkerController.history),
    path("workers/<int:worker_id>/photo/", WorkerPhotoController.photo),
    path("files/<str:token>/", WorkerPhotoController.download),
]
