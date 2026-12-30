from django.urls import path

from smly_apps.notifications.consumers import (
    ApprovalConsumer,
    ChatConsumer,
    ComplaintConsumer,
    GuardConsumer,
    NotificationConsumer,
    VisitorConsumer,
)

websocket_urlpatterns = [
    path("ws/visitors/", VisitorConsumer.as_asgi()),
    path("ws/visitor-approvals/", ApprovalConsumer.as_asgi()),
    path("ws/guard-activity/", GuardConsumer.as_asgi()),
    path("ws/notifications/", NotificationConsumer.as_asgi()),
    path("ws/complaints/", ComplaintConsumer.as_asgi()),
    path("ws/chat/", ChatConsumer.as_asgi()),
]
