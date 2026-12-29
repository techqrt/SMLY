"""Sends what is queued. A delivery is claimed before it is sent, so it is not sent twice."""
import datetime as dt
import logging

from celery import shared_task
from django.db.models import F
from django.utils import timezone

from smly_apps.notifications.email import send_mail
from smly_apps.notifications.models import ChannelAccount, Device, NotificationDelivery
from smly_apps.notifications.sender import GONE, SENT, push_sender

logger = logging.getLogger(__name__)

Status = NotificationDelivery.Status
ATTEMPTS = 4
STUCK = dt.timedelta(minutes=10)
TOO_OLD = dt.timedelta(days=1)


class Skip(Exception):
    """Nothing to send with, or nowhere to send to."""


def _push(notification) -> None:
    sender = push_sender()
    if sender is None:
        raise Skip("Push is not configured")
    devices = Device.objects.filter(
        user_id=notification.user_id, session__revoked_at__isnull=True, session__expires_at__gt=timezone.now()
    )
    data = {"event": notification.event, "notificationId": notification.pk, **notification.data}
    data = {name: str(value) for name, value in data.items()}
    sent = failed = 0
    for device in devices:
        try:
            result = sender.send(device.token, notification.title, notification.body, data)
        except Exception:
            # One bad phone or a network fault must not stop the rest.
            logger.exception("Push to device %s failed", device.pk)
            failed += 1
            continue
        if result == GONE:
            device.delete()
        elif result == SENT:
            sent += 1
        else:
            failed += 1
    if not sent:
        if failed:
            raise RuntimeError("Refused")
        raise Skip("No device")


def _email(notification) -> None:
    account = ChannelAccount.objects.filter(
        society_id=notification.society_id, channel="email", is_active=True
    ).first()
    if account is None:
        raise Skip("The society has no email account")
    if not notification.user.email:
        raise Skip("No email address")
    subject = f"{notification.society.name}: {notification.title}"
    send_mail(account, notification.user.email, subject, notification.body)


SENDERS = {"push": _push, "email": _email}


def send_one(pk: int) -> None:
    mine = NotificationDelivery.objects.filter(pk=pk)
    claimed = mine.filter(status=Status.QUEUED).update(
        status=Status.SENDING, attempts=F("attempts") + 1, updated_at=timezone.now()
    )
    if not claimed:
        return
    row = mine.select_related("notification__user", "notification__society").get()
    changes = {"status": Status.SENT, "sent_at": timezone.now(), "reason": ""}
    try:
        if not row.notification.user.is_active:
            raise Skip("The account is deactivated")
        if row.notification.created_at < timezone.now() - TOO_OLD:
            raise Skip("Too old to send")
        SENDERS[row.channel](row.notification)
    except Skip as skip:
        changes = {"status": Status.SKIPPED, "reason": str(skip)}
    except Exception as error:
        # The kind of fault only: provider messages can carry addresses or credentials.
        logger.warning("Delivery %s failed: %s", pk, type(error).__name__)
        status = Status.FAILED if row.attempts >= ATTEMPTS else Status.QUEUED
        changes = {"status": status, "reason": type(error).__name__}
    mine.update(updated_at=timezone.now(), **changes)


@shared_task(ignore_result=True)
def deliver(ids: list) -> None:
    for pk in ids:
        send_one(pk)


@shared_task(ignore_result=True)
def sweep() -> None:
    """Sends what was never picked up or has to be tried again."""
    NotificationDelivery.objects.filter(status=Status.SENDING, updated_at__lt=timezone.now() - STUCK).update(
        status=Status.QUEUED
    )
    queued = NotificationDelivery.objects.filter(status=Status.QUEUED).order_by("pk")
    deliver(list(queued.values_list("pk", flat=True)[:2000]))
