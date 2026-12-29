from django.urls import path

from smly_apps.notifications.consumers import (
    ApprovalConsumer,
    ComplaintConsumer,
    GuardConsumer,
    VisitorConsumer,
)

websocket_urlpatterns = [
    path("ws/visitors/", VisitorConsumer.as_asgi()),
    path("ws/visitor-approvals/", ApprovalConsumer.as_asgi()),
    path("ws/guard-activity/", GuardConsumer.as_asgi()),
    path("ws/complaints/", ComplaintConsumer.as_asgi()),
]
