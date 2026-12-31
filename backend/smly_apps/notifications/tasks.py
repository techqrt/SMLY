"""Sends what is queued. A delivery is claimed before it is sent, so it is not sent twice."""
import datetime as dt
import logging

from celery import shared_task
from django.db.models import Case, F, IntegerField, Q, When
from django.utils import timezone

from smly_apps.access.holders import holders_of
from smly_apps.access.permission_registry import Perm
from smly_apps.notifications.email import send_mail
from smly_apps.notifications.models import (
    Category,
    ChannelAccount,
    Device,
    NotificationDelivery,
    NotificationTemplate,
)
from smly_apps.notifications.providers import provider
from smly_apps.notifications.sender import GONE, SENT, push_sender
from smly_apps.notifications.templates import fill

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


def _account(notification, channel: str) -> ChannelAccount:
    account = ChannelAccount.objects.filter(
        society_id=notification.society_id, channel=channel, is_active=True
    ).first()
    if account is None:
        raise Skip(f"The society has no {channel} account")
    return account


def _template(notification, channel: str):
    return NotificationTemplate.objects.filter(
        society_id=notification.society_id, event=notification.event, channel=channel, is_active=True
    ).first()


def _fill(text: str, notification) -> str:
    try:
        return fill(text, notification)
    except KeyError:
        raise Skip("The template asks for something this message does not have") from None


def _email(notification) -> None:
    account = _account(notification, "email")
    if not notification.user.email:
        raise Skip("No email address")
    subject, body = f"{notification.society.name}: {notification.title}", notification.body
    template = _template(notification, "email")
    if template:
        subject = _fill(template.subject, notification) if template.subject else subject
        body = _fill(template.body, notification)
    send_mail(account, notification.user.email, subject, body)


def _to_phone(channel: str):
    def send(notification) -> None:
        sender = provider(channel)
        if sender is None:
            raise Skip(f"No {channel} provider is connected")
        account = _account(notification, channel)
        template = _template(notification, channel)
        if template is None:
            raise Skip("No approved template")
        if not notification.user.phone:
            raise Skip("No phone number")
        sender.send(account, notification.user.phone, _fill(template.body, notification),
                    template.provider_template_id)

    return send


SENDERS = {"push": _push, "email": _email, "sms": _to_phone("sms"), "whatsapp": _to_phone("whatsapp")}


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
    if changes["status"] == Status.FAILED and row.channel != "push":
        _tell_admins(row.notification.society, row.channel)


def _tell_admins(society, channel: str) -> None:
    """Once a day for each channel; a society's broken sender is otherwise seen by nobody."""
    # Imported here: `events` imports this module.
    from smly_apps.notifications.events import publish

    publish(
        "sender_failed", {"societyId": society.pk, "channel": channel}, [],
        users=holders_of(society.pk, Perm.notification_manage), title="Messages are not going out",
        body=f"{channel.upper()} messages of {society.name} are failing. Check the account and send a test.",
        dedupe=f"sender-failed:{society.pk}:{channel}:{timezone.now():%Y-%m-%d}", queue=False,
    )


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
    Device.objects.filter(Q(session__revoked_at__isnull=False) | Q(session__expires_at__lte=timezone.now())).delete()
    # Emergencies first.
    queued = NotificationDelivery.objects.filter(status=Status.QUEUED).order_by(
        Case(When(notification__category=Category.EMERGENCY, then=0), default=1, output_field=IntegerField()), "pk"
    )
    deliver(list(queued.values_list("pk", flat=True)[:2000]))
