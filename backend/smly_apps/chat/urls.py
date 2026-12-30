"""Mounted at `api/v1/chat/`."""
from django.urls import path

from smly_apps.chat.controllers import MessageController, ModerationController

urlpatterns = [
    path("messages/", MessageController.collection),
    path("messages/<int:message_id>/", MessageController.detail),
    path("messages/<int:message_id>/report/", ModerationController.report),
    path("messages/<int:message_id>/photo/", MessageController.photo),
    path("files/<str:token>/", MessageController.download),
    path("read/", MessageController.read),
    path("notifications/", MessageController.notifications),
    path("reports/", ModerationController.reports),
    path("mutes/", ModerationController.mutes),
    path("mutes/<int:mute_id>/", ModerationController.unmute),
]
