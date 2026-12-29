import logging

from celery import shared_task
from django.utils import timezone

from smly_apps.notifications.models import Device
from smly_apps.notifications.sender import GONE, push_sender

logger = logging.getLogger(__name__)


@shared_task(ignore_result=True)
def send_push(user_ids: list, title: str, body: str, data: dict) -> int:
    sender = push_sender()
    if sender is None:
        return 0
    devices = Device.objects.filter(
        user_id__in=user_ids, user__is_active=True, session__revoked_at__isnull=True,
        session__expires_at__gt=timezone.now(),
    )
    sent = 0
    for device in devices:
        try:
            result = sender.send(device.token, title, body, data)
        except Exception:
            # One bad phone or a network fault must not stop the rest.
            logger.exception("Push to device %s failed", device.pk)
            continue
        if result == GONE:
            device.delete()
        else:
            sent += result == "sent"
    return sent
