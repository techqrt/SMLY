"""The sockets. The server only pushes; answers go through the REST endpoints.

A client connects and sends `{"token": "<access token>"}` first, so that no token is ever in
an address. It gets `{"type": "ready"}`, then events.
"""
import asyncio
import json

from channels.db import database_sync_to_async
from channels.generic.websocket import AsyncWebsocketConsumer
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import AccessToken

from smly_apps.access.permission_registry import Perm
from smly_apps.accounts.models import User, UserSession
from smly_apps.accounts.sessions import SESSION_CLAIM
from smly_apps.chat.access import open_societies
from smly_apps.common.tenancy import build_scope
from smly_apps.notifications.events import (
    APPROVALS,
    COMMON_COMPLAINTS,
    COMPLAINTS,
    GUARD,
    VISITORS,
    flat_group,
    society_group,
    user_group,
)
from smly_apps.visitors.access import approver_occupancies, viewer_occupancies

AUTH_SECONDS = 10
NOTIFICATIONS = "notifications"
CHAT = "chat"
UNAUTHORIZED, FORBIDDEN = 4401, 4403
# Who may listen to a topic: the permission for staff, and which residents.
TOPICS = {
    VISITORS: (Perm.visitor_view, viewer_occupancies),
    APPROVALS: (Perm.visitor_view, approver_occupancies),
    GUARD: (Perm.security_manage, None),
    COMPLAINTS: (Perm.complaint_view, viewer_occupancies),
}


def allowed_groups(topic: str, user_id: int, session_id: str) -> set | None:
    """None when the sign-in has ended."""
    user = User.objects.filter(pk=user_id, is_active=True).first()
    if user is None or not UserSession.active_for(user).filter(pk=session_id).exists():
        return None
    if topic == NOTIFICATIONS:
        # One's own inbox, whatever the role.
        return {user_group(user.pk)}
    if topic == CHAT:
        return {society_group(pk, CHAT) for pk in open_societies(build_scope(user), user)}
    permission, residents = TOPICS[topic]
    scope = build_scope(user)
    staff = scope.restrict_to_permissions((permission,)).society_ids
    groups = {society_group(pk, topic) for pk in staff}
    if residents:
        homes = list(residents(user, scope.society_ids).values_list("flat_id", "society_id"))
        groups |= {flat_group(flat_id, topic) for flat_id, _ in homes}
        if topic == COMPLAINTS:
            groups |= {society_group(society_id, COMMON_COMPLAINTS) for _, society_id in homes}
    return groups


class EventConsumer(AsyncWebsocketConsumer):
    topic = ""

    async def connect(self):
        self.identity = None
        self.joined = set()
        self.last_event = ""
        await self.accept()
        self.timer = asyncio.ensure_future(self._expire())

    async def disconnect(self, code):
        self.timer.cancel()
        for group in self.joined:
            await self.channel_layer.group_discard(group, self.channel_name)

    async def receive(self, text_data=None, bytes_data=None):
        if self.identity:
            return
        try:
            token = AccessToken(json.loads(text_data[:4096])["token"])
            identity = (int(token["user_id"]), token[SESSION_CLAIM])
        except (TokenError, ValueError, KeyError, TypeError):
            await self.close(UNAUTHORIZED)
            return
        groups = await database_sync_to_async(allowed_groups)(self.topic, *identity)
        if not groups:
            await self.close(UNAUTHORIZED if groups is None else FORBIDDEN)
            return
        self.identity, self.joined = identity, groups
        self.timer.cancel()
        for group in groups:
            await self.channel_layer.group_add(group, self.channel_name)
        await self.send(json.dumps({"type": "ready"}))

    async def smly_event(self, message):
        # Asked again for every event: access may have ended since the socket opened.
        groups = await database_sync_to_async(allowed_groups)(self.topic, *self.identity)
        if groups is None:
            await self.close(UNAUTHORIZED)
        elif message["group"] in groups and message["id"] != self.last_event:
            self.last_event = message["id"]
            await self.send(json.dumps({"type": "event", "event": message["event"], "data": message["data"]}))

    async def _expire(self):
        await asyncio.sleep(AUTH_SECONDS)
        await self.close(UNAUTHORIZED)


class VisitorConsumer(EventConsumer):
    topic = VISITORS


class ApprovalConsumer(EventConsumer):
    topic = APPROVALS


class ComplaintConsumer(EventConsumer):
    topic = COMPLAINTS


class NotificationConsumer(EventConsumer):
    topic = NOTIFICATIONS


class GuardConsumer(EventConsumer):
    topic = GUARD


class ChatConsumer(EventConsumer):
    topic = CHAT
