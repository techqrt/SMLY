"""Tells open sockets and phones that something happened. A failure never fails the request."""
import logging
import uuid

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction

from smly_apps.notifications.tasks import send_push

logger = logging.getLogger(__name__)

VISITORS, APPROVALS, GUARD = "visitors", "approvals", "guard"
# Common-area complaints go to every resident, so they need a group of their own.
COMPLAINTS, COMMON_COMPLAINTS = "complaints", "complaints-common"


def society_group(society_id: int, topic: str) -> str:
    return f"society.{society_id}.{topic}"


def flat_group(flat_id: int, topic: str) -> str:
    return f"flat.{flat_id}.{topic}"


def publish(event: str, data: dict, groups: list, users: list = (), title: str = "", body: str = "") -> None:
    """Call inside the transaction: nothing leaves unless it commits."""
    message = {"type": "smly.event", "id": uuid.uuid4().hex, "event": event, "data": data}
    users = sorted(set(users))
    push = {name: str(value) for name, value in {"event": event, **data}.items()}

    def deliver() -> None:
        layer = get_channel_layer()
        for group in groups:
            try:
                async_to_sync(layer.group_send)(group, {**message, "group": group})
            except Exception:
                logger.exception("Could not publish %s to %s", event, group)
        if users:
            try:
                send_push.apply_async(args=(users, title, body, push), retry=False)
            except Exception:
                logger.exception("Could not queue the push for %s", event)

    transaction.on_commit(deliver)


def publish_guard(event: str, society_id: int, data: dict) -> None:
    publish(event, {"societyId": society_id, **data}, [society_group(society_id, GUARD)])
