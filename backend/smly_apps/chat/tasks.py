"""A phone push for a new message. Push only: no inbox entry, email or SMS, or the chat would
bury everything else there."""
import logging

from celery import shared_task
from django.utils import timezone

from smly_apps.access.holders import holders_of
from smly_apps.access.permission_registry import Perm
from smly_apps.chat.access import is_on
from smly_apps.chat.models import ChatMember, ChatMessage
from smly_apps.notifications.models import Device
from smly_apps.notifications.sender import GONE, push_sender
from smly_apps.residents.models import Occupancy

logger = logging.getLogger(__name__)

QUEUE = "chat"  # many and slow to send, so other alerts do not wait behind them


def recipients(message: ChatMessage) -> set:
    residents = Occupancy.objects.filter(
        society_id=message.society_id, end_date__isnull=True, resident__is_active=True,
        resident__user__is_active=True,
    ).values_list("resident__user_id", flat=True)
    off = ChatMember.objects.filter(society_id=message.society_id, push=False).values_list("user_id", flat=True)
    people = set(residents) | set(holders_of(message.society_id, Perm.chat_moderate))
    return people - set(off) - {message.sender_id}


@shared_task
def push_message(message_id: int) -> int:
    message = (
        ChatMessage.objects.select_related("society__organization")
        .filter(pk=message_id, removed_at__isnull=True).first()
    )
    sender = push_sender()
    if message is None or sender is None or not is_on(message.society):
        return 0
    devices = Device.objects.filter(
        user_id__in=recipients(message), session__revoked_at__isnull=True,
        session__expires_at__gt=timezone.now(),
    )
    title = f"{message.society.name} chat"[:150]
    body = f"{message.sender_label}: {message.text or 'Photo'}"[:150]
    data = {"event": "chat_message", "societyId": str(message.society_id), "messageId": str(message.pk)}
    sent = 0
    for device in devices.iterator():
        try:
            if sender.send(device.token, title, body, data) == GONE:
                device.delete()
            else:
                sent += 1
        except Exception as error:
            # One bad phone or a network fault must not stop the rest.
            logger.warning("Chat push to device %s failed: %s", device.pk, type(error).__name__)
    return sent
