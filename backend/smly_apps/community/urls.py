"""Mounted at `api/v1/community/`."""
from django.urls import path

from smly_apps.community.controllers.community import (
    FileController,
    ReplyController,
    announcements,
    events,
    notices,
)

urlpatterns = [
    path("community-files/<str:token>/", FileController.download),
    path("events/<int:post_id>/reply/", ReplyController.reply),
    path("events/<int:post_id>/replies/", ReplyController.replies),
]
for name, controller in (("announcements", announcements), ("notices", notices), ("events", events)):
    urlpatterns += [
        path(f"{name}/", controller.collection),
        path(f"{name}/<int:post_id>/", controller.detail),
        path(f"{name}/<int:post_id>/files/", controller.upload),
        path(f"{name}/<int:post_id>/files/<int:file_id>/", controller.file),
    ]
