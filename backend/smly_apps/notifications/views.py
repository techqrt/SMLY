"""The caller's own inbox and choices, and the society's sender accounts."""
import datetime as dt

from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.notifications.email import addresses, public, send_mail
from smly_apps.notifications.events import publish, user_group
from smly_apps.notifications.models import ChannelAccount, Notification, NotificationPreference
from smly_apps.notifications.preferences import chosen
from smly_apps.notifications.providers import provider
from smly_apps.organizations.models import Organization
from smly_apps.payments.crypto import encrypt
from smly_apps.units.views.common import lock_society

KEPT_IN_INBOX = dt.timedelta(days=30)
COLUMNS = {
    "id": "notificationId",
    "society_id": "societyId",
    "category": "category",
    "event": "event",
    "title": "title",
    "body": "body",
    "data": "data",
    "read_at": "readAt",
    "created_at": "createdAt",
}
ACCOUNT_COLUMNS = {
    "society_id": "societyId",
    "channel": "channel",
    "sender": "sender",
    "host": "host",
    "port": "port",
    "username": "username",
    "otp_template_id": "otpTemplateId",
    "is_active": "isActive",
}


def inbox_of(scope: TenantScope, user):
    """The last 30 days, and nothing from a society the person can no longer reach."""
    return Notification.objects.filter(
        user=user, society_id__in=scope.society_ids, hidden_at__isnull=True,
        created_at__gte=timezone.now() - KEPT_IN_INBOX,
    )


class InboxView:
    data_get = "Data fetched successfully"
    data_read = "Marked as read"
    data_removed = "Notification removed"
    data_saved = "Saved"

    def get_all_extract(self, params: GetAll, scope: TenantScope, user):
        queryset = apply_list_params(
            inbox_of(scope, user).order_by("-created_at", "-pk"), params, search_fields=("title", "body")
        )
        found, meta = paginate(queryset.values(*COLUMNS), params)
        return success_response(self.data_get, {"data": map_rows(found, COLUMNS, params.values), **meta})

    def get_extract(self, scope: TenantScope, user, pk: int):
        row = inbox_of(scope, user).filter(pk=pk).values(*COLUMNS).first()
        if row is None:
            raise Http404
        return success_response(self.data_get, map_rows([row], COLUMNS)[0])

    def read_extract(self, scope: TenantScope, user, pk: int):
        mine = inbox_of(scope, user).filter(pk=pk)
        if not mine.exists():
            raise Http404
        mine.filter(read_at__isnull=True).update(read_at=timezone.now())
        self._badge(scope, user)
        return success_response(self.data_read)

    def read_all_extract(self, scope: TenantScope, user, up_to: int | None = None):
        """`up_to` is the newest one on the screen, so that a later one stays unread."""
        unread = inbox_of(scope, user).filter(read_at__isnull=True)
        if up_to:
            unread = unread.filter(pk__lte=up_to)
        unread.update(read_at=timezone.now())
        self._badge(scope, user)
        return success_response(self.data_read)

    @staticmethod
    def _badge(scope: TenantScope, user) -> None:
        """Tells the person's other open screens."""
        count = inbox_of(scope, user).filter(read_at__isnull=True).count()
        publish("notifications_read", {"unread": count}, [user_group(user.pk)])

    def unread_extract(self, scope: TenantScope, user):
        count = inbox_of(scope, user).filter(read_at__isnull=True).count()
        return success_response(self.data_get, {"unread": count})

    def remove_extract(self, scope: TenantScope, user, pk: int):
        if not inbox_of(scope, user).filter(pk=pk).update(hidden_at=timezone.now()):
            raise Http404
        self._badge(scope, user)
        return success_response(self.data_removed)

    def preferences_extract(self, user, message: str = ""):
        data = [
            {"category": category, "channel": channel, "enabled": enabled}
            for (category, channel), enabled in chosen(user.pk).items()
        ]
        return success_response(message or self.data_get, data)

    def set_preference_extract(self, params: dict, user):
        NotificationPreference.objects.update_or_create(
            user=user, category=params["category"], channel=params["channel"],
            defaults={"enabled": params["enabled"]},
        )
        return self.preferences_extract(user, self.data_saved)


class AccountView:
    data_get = "Data fetched successfully"
    data_saved = "Account saved"
    data_tested = "The test message was sent"

    def test_extract(self, channel: str, society_id: int | None, actor):
        """A message to the caller's own address, now, so that a wrong setup is seen at once."""
        account = ChannelAccount.objects.filter(society_id=society_id, channel=channel, is_active=True).first()
        if account is None:
            raise Http404
        to = actor.email if channel == "email" else actor.phone
        if not to:
            raise ValidationError({"channel": f"Your account has no {'email address' if channel == 'email' else 'phone'}"})
        sender = None if channel == "email" else provider(channel)
        if channel != "email" and sender is None:
            raise Conflict(f"No {channel} provider is connected")
        text = "This is a test message from SMLY."
        try:
            if channel == "email":
                send_mail(account, to, "SMLY test message", text)
            else:
                sender.send(account, to, text, account.otp_template_id)
        except Exception as error:
            # The kind of fault only: provider messages can carry addresses or credentials.
            raise Conflict(f"The test message was not sent ({type(error).__name__})") from None
        return success_response(self.data_tested)

    def get_extract(self, scope: TenantScope, society_id: int):
        if society_id not in scope.society_ids:
            raise Http404
        return self._list(society_id)

    def platform_get_extract(self):
        return self._list(None)

    def save_extract(self, params: dict, scope: TenantScope, actor):
        values = dict(params)
        society_id = values.pop("society_id")
        with transaction.atomic():
            society = lock_society(scope, society_id)
            self._save(values, society.organization_id, society, actor)
        return self._list(society_id, self.data_saved)

    def platform_save_extract(self, params: dict, organization_id: int, actor):
        with transaction.atomic():
            Organization.objects.select_for_update(no_key=True).get(pk=organization_id)
            self._save(dict(params), organization_id, None, actor)
        return self._list(None, self.data_saved)

    def _list(self, society_id: int | None, message: str = ""):
        rows = ChannelAccount.objects.filter(society_id=society_id).order_by("channel")
        return success_response(message or self.data_get, map_rows(rows.values(*ACCOUNT_COLUMNS), ACCOUNT_COLUMNS))

    @staticmethod
    def _save(values: dict, organization_id: int, society, actor) -> None:
        channel, password = values.pop("channel"), values.pop("password", "")
        account = ChannelAccount.objects.filter(
            organization_id=organization_id, society=society, channel=channel
        ).first()
        moved = account and any(
            name in values and getattr(account, name) != values[name] for name in ("host", "port", "username")
        )
        if not password and (account is None or moved):
            # A saved password must never be sent to a server it was not typed for.
            raise ValidationError({"password": "Give the password or API key"})
        account = account or ChannelAccount(organization_id=organization_id, society=society, channel=channel)
        for name, value in values.items():
            setattr(account, name, value)
        if channel == "email":
            found = addresses(account.host, account.port)
            if found and not public(found):
                raise ValidationError({"host": "This address is not a public mail server"})
        if password:
            account.secret = encrypt(password)
        account.save()
        record_audit(
            action="channel_account_saved", entity=account, actor=actor,
            new_values={"channel": channel, "sender": account.sender, "host": account.host,
                        "is_active": account.is_active},
            organization_id=organization_id, society_id=account.society_id,
        )
