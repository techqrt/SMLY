"""Mounted at `api/v1/meetings/`."""
from django.urls import path

from smly_apps.meetings.controllers import MeetingController, MeetingFileController

urlpatterns = [
    path("", MeetingController.collection),
    path("meeting-files/<str:token>/", MeetingFileController.download),
    path("<int:meeting_id>/", MeetingController.detail),
    path("<int:meeting_id>/minutes/", MeetingController.minutes),
    path("<int:meeting_id>/minutes/publish/", MeetingController.publish),
    path("<int:meeting_id>/minutes/amend/", MeetingController.amend),
    path("<int:meeting_id>/files/", MeetingFileController.upload),
    path("<int:meeting_id>/files/<int:file_id>/", MeetingFileController.detail),
]
