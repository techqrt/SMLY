"""Tells open sockets and phones that something happened. A failure never fails the request."""
import logging
import uuid

from asgiref.sync import async_to_sync
from channels.layers import get_channel_layer
from django.db import transaction

from smly_apps.notifications.inbox import store
from smly_apps.notifications.tasks import deliver

logger = logging.getLogger(__name__)

VISITORS, APPROVALS, GUARD = "visitors", "approvals", "guard"
URGENT_QUEUE = "urgent"
LOT = 200
# Common-area complaints go to every resident, so they need a group of their own.
COMPLAINTS, COMMON_COMPLAINTS = "complaints", "complaints-common"


def society_group(society_id: int, topic: str) -> str:
    return f"society.{society_id}.{topic}"


def flat_group(flat_id: int, topic: str) -> str:
    return f"flat.{flat_id}.{topic}"


def user_group(user_id: int) -> str:
    return f"user.{user_id}.notifications"


def publish(
    event: str, data: dict, groups: list, users: list = (), title: str = "", body: str = "",
    required: bool = False, dedupe: str | None = None, queue: bool = True,
    broadcast=None, strict: bool = False,
) -> None:
    """Call inside the transaction: nothing leaves unless it commits.

    `users` get an inbox entry and what they chose to be sent. With `queue=False` the sending
    waits for the next sweep, so a bulk run does not call the broker once per person. With
    `strict=True` a fault is raised: for messages whose whole point is to reach people.
    """
    message = {"type": "smly.event", "id": uuid.uuid4().hex, "event": event, "data": data}
    deliveries, told = [], []
    if users:
        try:
            # A savepoint: a fault here must not undo or fail what is being announced.
            with transaction.atomic():
                deliveries, told = store(event, data, list(users), title, body, required, dedupe, broadcast)
        except Exception:
            if strict:
                raise
            logger.exception("Could not store the notification for %s", event)

    def send() -> None:
        layer = get_channel_layer()
        for group in [*groups, *(user_group(pk) for pk in told)]:
            try:
                async_to_sync(layer.group_send)(group, {**message, "group": group})
            except Exception:
                logger.exception("Could not publish %s to %s", event, group)
        if deliveries and queue:
            try:
                _queue(event, deliveries)
            except Exception:
                # Still queued in the database; the sweep sends it.
                logger.exception("Could not queue the delivery for %s", event)

    transaction.on_commit(send)


def _queue(event: str, deliveries: list) -> None:
    """An emergency has a queue of its own; the rest go in small lots, so none holds a worker long."""
    if event.startswith("emergency"):
        deliver.apply_async(args=(deliveries,), queue=URGENT_QUEUE, retry=False)
        return
    for start in range(0, len(deliveries), LOT):
        deliver.apply_async(args=(deliveries[start:start + LOT],), retry=False)


def publish_guard(event: str, society_id: int, data: dict) -> None:
    publish(event, {"societyId": society_id, **data}, [society_group(society_id, GUARD)])
