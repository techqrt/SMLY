import datetime as dt
import logging
import uuid

from django.db import transaction
from django.http import FileResponse, Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, Throttled, ValidationError

from smly_apps.accounts.models import User
from smly_apps.audit.writer import record_audit
from smly_apps.chat.access import moderated, open_societies, room
from smly_apps.chat.models import ChatMember, ChatMessage, ChatMute, ChatReport
from smly_apps.chat.tasks import push_message
from smly_apps.common.exceptions import Conflict
from smly_apps.common.files import IMAGES, LINK_SECONDS, PNG, check_upload, download, make_token, read_token
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope, build_scope
from smly_apps.notifications.events import publish, society_group
from smly_apps.residents.access import current_occupancies

logger = logging.getLogger(__name__)

CHAT = "chat"
SALT = "chat-file"
PER_MINUTE = 20
REPORT_COLUMNS = {
    "id": "reportId",
    "message_id": "messageId",
    "message__sender_label": "sender",
    "message__text": "text",
    "message__removed_at": "removedAt",
    "reason": "reason",
    "reporter__name": "reportedBy",
    "created_at": "createdAt",
}
MUTE_COLUMNS = {"id": "muteId", "user__name": "name", "created_at": "createdAt"}


def _member(society, user) -> ChatMember:
    member, _ = ChatMember.objects.get_or_create(
        society=society, user=user, defaults={"organization_id": society.organization_id}
    )
    return member


def _muted(society_id: int, user) -> bool:
    return ChatMute.objects.filter(society_id=society_id, user=user, ended_at__isnull=True).exists()


def _label(scope: TenantScope, user, society_id: int) -> str:
    if society_id in moderated(scope):
        return "Admin"
    home = (
        current_occupancies(user, [society_id]).select_related("flat__wing", "flat__building")
        .order_by("pk").first()
    )
    flat = home.flat
    place = f"{flat.wing.name if flat.wing else flat.building.name}-{flat.number}"
    return f"{user.name or 'Resident'} ({place})"[:200]


def _shape(row: ChatMessage, user, moderator: bool) -> dict:
    hidden = row.removed_at is not None and not moderator
    return {
        "messageId": row.pk,
        "societyId": row.society_id,
        "sender": row.sender_label,
        "mine": row.sender_id == user.pk,
        "text": "" if hidden else row.text,
        "hasPhoto": bool(row.photo) and not hidden,
        "removed": row.removed_at is not None,
        "createdAt": row.created_at,
    }


def _announce(event: str, row: ChatMessage) -> None:
    data = {"societyId": row.society_id, "messageId": row.pk}
    publish(event, data, [society_group(row.society_id, CHAT)])


def _queue_push(message_id: int) -> None:
    try:
        push_message.apply_async(args=(message_id,), retry=False)
    except Exception as error:
        # The message is saved and shown; only the phone alert is lost.
        logger.warning("Could not queue the push for message %s: %s", message_id, type(error).__name__)


def _message(scope: TenantScope, user, message_id: int, lock: bool = False) -> ChatMessage:
    """A message of a room the caller is in."""
    queryset = ChatMessage.objects.filter(pk=message_id, society_id__in=open_societies(scope, user))
    if lock:
        queryset = queryset.select_for_update(of=("self",), no_key=True)
    row = queryset.first()
    if row is None:
        raise Http404
    return row


class MessageView:
    data_get = "Data fetched successfully"
    data_send = "Sent"
    data_delete = "Message removed"
    data_read = "Marked as read"
    data_push = "Saved"

    def get_extract(self, params: dict, scope: TenantScope, user):
        """Newest first. With `after_id`, what came since, oldest first."""
        society = room(scope, user, params["society_id"])
        messages = ChatMessage.objects.filter(society=society)
        if params["after_id"]:
            found = messages.filter(pk__gt=params["after_id"]).order_by("pk")
        else:
            found = messages.order_by("-pk")
            if params["before_id"]:
                found = found.filter(pk__lt=params["before_id"])
        found = list(found[: params["limit"] + 1])
        member = ChatMember.objects.filter(society=society, user=user).first()
        unread = messages.filter(pk__gt=member.last_read_id if member else 0, removed_at__isnull=True)
        moderator = society.pk in moderated(scope)
        return success_response(self.data_get, {
            "messages": [_shape(row, user, moderator) for row in found[: params["limit"]]],
            "hasMore": len(found) > params["limit"],
            "unread": unread.exclude(sender=user).count(),
            "pushEnabled": member.push if member else True,
            "muted": _muted(society.pk, user),
        })

    def send_extract(self, params: dict, scope: TenantScope, user):
        photo, text = params["photo"], params["text"]
        if not text and photo is None:
            raise ValidationError({"text": "Write a message or attach a photo"})
        suffix = check_upload(photo, IMAGES, "photo")[1] if photo is not None else ""
        with transaction.atomic():
            society = room(scope, user, params["society_id"])
            # The person's own row is the lock, so parallel sends cannot slip past the limit.
            member = ChatMember.objects.select_for_update(no_key=True).get(pk=_member(society, user).pk)
            if _muted(society.pk, user):
                raise PermissionDenied("An admin has muted you in this chat")
            recent = ChatMessage.objects.filter(
                sender=user, society=society, created_at__gt=timezone.now() - dt.timedelta(minutes=1)
            )
            if recent.count() >= PER_MINUTE:
                raise Throttled(detail="Too many messages. Wait a minute.")
            row = ChatMessage(
                society=society, sender=user, sender_label=_label(scope, user, society.pk), text=text
            )
            if photo is not None:
                photo.name = f"{uuid.uuid4().hex}{suffix}"
                row.photo = photo
            row.save()
            member.last_read_id = row.pk
            member.save(update_fields=["last_read_id", "updated_at"])
            _announce("chat_message", row)
            transaction.on_commit(lambda: _queue_push(row.pk))
        return success_response(
            self.data_send, _shape(row, user, society.pk in moderated(scope)), status.HTTP_201_CREATED
        )

    def delete_extract(self, scope: TenantScope, user, message_id: int):
        with transaction.atomic():
            row = _message(scope, user, message_id, lock=True)
            moderator = row.society_id in moderated(scope)
            if row.sender_id != user.pk and not moderator:
                raise PermissionDenied("Only the sender or an admin removes a message")
            if row.removed_at:
                raise Conflict("This message is already removed")
            row.removed_at, row.removed_by = timezone.now(), user
            row.save(update_fields=["removed_at", "removed_by", "updated_at"])
            # The words stay in the message row; the audit log keeps only who removed what.
            record_audit(
                action="chat_message_removed", entity=row, actor=user,
                new_values={"by_admin": row.sender_id != user.pk},
                organization_id=row.organization_id, society_id=row.society_id,
            )
            _announce("chat_message_removed", row)
        return success_response(self.data_delete, _shape(row, user, moderator))

    def read_extract(self, params: dict, scope: TenantScope, user):
        with transaction.atomic():
            society = room(scope, user, params["society_id"])
            if not ChatMessage.objects.filter(society=society, pk=params["message_id"]).exists():
                raise Http404
            member = ChatMember.objects.select_for_update(no_key=True).get(pk=_member(society, user).pk)
            member.last_read_id = max(member.last_read_id, params["message_id"])
            member.save(update_fields=["last_read_id", "updated_at"])
        return success_response(self.data_read)

    def push_extract(self, params: dict, scope: TenantScope, user):
        society = room(scope, user, params["society_id"])
        member = _member(society, user)
        member.push = params["enabled"]
        member.save(update_fields=["push", "updated_at"])
        return success_response(self.data_push, {"pushEnabled": member.push})


class ModerationView:
    data_get = "Data fetched successfully"
    data_report = "Reported to the admin"
    data_mute = "Muted"
    data_unmute = "Unmuted"

    def report_extract(self, params: dict, scope: TenantScope, user, message_id: int):
        with transaction.atomic():
            row = _message(scope, user, message_id, lock=True)
            if row.sender_id == user.pk:
                raise ValidationError(["You cannot report your own message"])
            if row.removed_at:
                raise Conflict("This message is already removed")
            if ChatReport.objects.filter(message=row, reporter=user).exists():
                raise Conflict("You have already reported this message")
            ChatReport.objects.create(
                society_id=row.society_id, organization_id=row.organization_id, message=row, reporter=user,
                reason=params["reason"],
            )
        return success_response(self.data_report, status_code=status.HTTP_201_CREATED)

    def reports_extract(self, params: GetAll, scope: TenantScope, user):
        rooms = moderated(scope) & open_societies(scope, user)
        queryset = apply_list_params(
            ChatReport.objects.filter(society_id__in=rooms).order_by("-pk"), params
        )
        found, meta = paginate(queryset.values(*REPORT_COLUMNS), params)
        return success_response(self.data_get, {"data": map_rows(found, REPORT_COLUMNS, params.values), **meta})

    def mutes_extract(self, params: GetAll, scope: TenantScope, user):
        rooms = moderated(scope) & open_societies(scope, user)
        queryset = apply_list_params(
            ChatMute.objects.filter(society_id__in=rooms, ended_at__isnull=True).order_by("-pk"), params
        )
        found, meta = paginate(queryset.values(*MUTE_COLUMNS), params)
        return success_response(self.data_get, {"data": map_rows(found, MUTE_COLUMNS, params.values), **meta})

    def mute_extract(self, params: dict, scope: TenantScope, actor):
        """The person is named by one of their messages, so no account ids are handed out."""
        with transaction.atomic():
            row = _message(scope, actor, params["message_id"], lock=True)
            if row.society_id not in moderated(scope):
                raise Http404
            if row.sender_id == actor.pk or row.sender_label == "Admin":
                raise ValidationError(["An admin cannot be muted"])
            if _muted(row.society_id, row.sender_id):
                raise Conflict("This person is already muted")
            mute = ChatMute.objects.create(
                society_id=row.society_id, organization_id=row.organization_id, user_id=row.sender_id,
                muted_by=actor,
            )
            self._audit("chat_muted", mute, actor)
        data = map_rows(list(ChatMute.objects.filter(pk=mute.pk).values(*MUTE_COLUMNS)), MUTE_COLUMNS)[0]
        return success_response(self.data_mute, data, status.HTTP_201_CREATED)

    def unmute_extract(self, scope: TenantScope, actor, mute_id: int):
        with transaction.atomic():
            mute = (
                ChatMute.objects.select_for_update(no_key=True)
                .filter(pk=mute_id, society_id__in=moderated(scope), ended_at__isnull=True).first()
            )
            if mute is None:
                raise Http404
            room(scope, actor, mute.society_id)
            mute.ended_at = timezone.now()
            mute.save(update_fields=["ended_at", "updated_at"])
            self._audit("chat_unmuted", mute, actor)
        return success_response(self.data_unmute)

    @staticmethod
    def _audit(action: str, mute: ChatMute, actor) -> None:
        record_audit(
            action=action, entity=mute, actor=actor,
            organization_id=mute.organization_id, society_id=mute.society_id,
        )


class PhotoView:
    data_link = "Link created"

    def link_extract(self, scope: TenantScope, user, message_id: int):
        row = self._visible(scope, user, message_id)
        token = make_token(SALT, {"message": row.pk, "user": user.pk})
        data = {"url": f"/api/v1/chat/files/{token}/", "expiresIn": LINK_SECONDS}
        return success_response(self.data_link, data)

    def download_extract(self, token: str) -> FileResponse:
        claim = read_token(SALT, token)
        user = User.objects.filter(pk=claim["user"], is_active=True).first()
        if user is None:
            raise Http404
        # Asked again: the message may be removed, or access ended, since the link was made.
        row = self._visible(build_scope(user), user, claim["message"])
        suffix = row.photo.name.rsplit(".", 1)[-1]
        content_type = PNG if suffix == "png" else "image/jpeg"
        return download(row.photo, f"chat-{row.pk}.{suffix}", content_type)

    @staticmethod
    def _visible(scope: TenantScope, user, message_id: int) -> ChatMessage:
        row = _message(scope, user, message_id)
        if not row.photo or (row.removed_at and row.society_id not in moderated(scope)):
            raise Http404
        return row
