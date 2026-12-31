from django.http import FileResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    parser_classes,
    permission_classes,
)
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.chat import serializers as shapes
from smly_apps.chat.views import MessageView, ModerationView, PhotoView
from smly_apps.common.permissions import IsMember, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of

TAGS = ["chat"]
CanModerate = has_permission(Perm.chat_moderate)

Page = envelope("ChatPage", shapes.ChatPageData())
One = envelope("ChatMessage", shapes.ChatMessageData())
Done = envelope("ChatDone")
Push = envelope("ChatPush", shapes.ChatPushData())
Mute = envelope("ChatMute", shapes.ChatMuteData())
Link = envelope("ChatPhotoLink", shapes.ChatLinkData())


@SerializerValidations(serializer=shapes.MessagesQuerySerializer).validate
def _messages(request: Request) -> Response:
    return MessageView().get_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=shapes.SendSerializer).validate
def _send(request: Request) -> Response:
    key = request.headers.get("Idempotency-Key", "")
    return MessageView().send_extract(request.params, key, request.scope, request.user)


@SerializerValidations(serializer=shapes.ReadSerializer).validate
def _read(request: Request) -> Response:
    return MessageView().read_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=shapes.PushSerializer).validate
def _push(request: Request) -> Response:
    return MessageView().push_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=shapes.ReportSerializer).validate
def _report(request: Request, message_id: int) -> Response:
    return ModerationView().report_extract(request.params, request.scope, request.user, message_id)


@SerializerValidations(serializer=shapes.ReportList).validate
def _reports(request: Request) -> Response:
    return ModerationView().reports_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=shapes.MuteList).validate
def _mutes(request: Request) -> Response:
    return ModerationView().mutes_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=shapes.MuteSerializer).validate
def _mute(request: Request) -> Response:
    return ModerationView().mute_extract(request.params, request.scope, request.user)


class MessageController:
    @extend_schema(methods=["GET"], parameters=[shapes.MessagesQuerySerializer], responses=Page, tags=TAGS)
    @extend_schema(
        methods=["POST"], responses=One, tags=TAGS,
        request={"application/json": shapes.SendSerializer, "multipart/form-data": shapes.SendSerializer},
        parameters=[OpenApiParameter("Idempotency-Key", OpenApiTypes.STR, OpenApiParameter.HEADER)],
    )
    @api_view(["GET", "POST"])
    @parser_classes([JSONParser, MultiPartParser])
    @permission_classes([IsMember])
    def collection(request: Request) -> Response:
        return _send(request) if request.method == "POST" else _messages(request)

    @extend_schema(responses=One, tags=TAGS)
    @api_view(["DELETE"])
    @permission_classes([IsMember])
    def detail(request: Request, message_id: int) -> Response:
        return MessageView().delete_extract(request.scope, request.user, message_id)

    @extend_schema(request=shapes.ReadSerializer, responses=Done, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([IsMember])
    def read(request: Request) -> Response:
        return _read(request)

    @extend_schema(request=shapes.PushSerializer, responses=Push, tags=TAGS)
    @api_view(["PUT"])
    @permission_classes([IsMember])
    def notifications(request: Request) -> Response:
        return _push(request)

    @extend_schema(responses=Link, tags=TAGS)
    @api_view(["GET"])
    @permission_classes([IsMember])
    def photo(request: Request, message_id: int) -> Response:
        return PhotoView().link_extract(request.scope, request.user, message_id)

    @extend_schema(responses={(200, "application/octet-stream"): OpenApiTypes.BINARY}, tags=TAGS)
    @api_view(["GET"])
    @authentication_classes([])
    @permission_classes([AllowAny])
    def download(request: Request, token: str) -> FileResponse:
        """The signed token is the permission; access is checked again when it is used."""
        return PhotoView().download_extract(token)


class ModerationController:
    @extend_schema(request=shapes.ReportSerializer, responses=Done, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([IsMember])
    def report(request: Request, message_id: int) -> Response:
        return _report(request, message_id=message_id)

    @extend_schema(
        operation_id="chat_reports_list", tags=TAGS,
        parameters=SwaggerPage.get_all_parameters((), tuple(shapes.FILTERS)),
        responses=envelope("ChatReportList", page_of("ChatReport", shapes.ChatReportData)),
    )
    @api_view(["GET"])
    @permission_classes([CanModerate])
    def reports(request: Request) -> Response:
        return _reports(request)

    @extend_schema(
        methods=["GET"], operation_id="chat_mutes_list", tags=TAGS,
        parameters=SwaggerPage.get_all_parameters((), tuple(shapes.FILTERS)),
        responses=envelope("ChatMuteList", page_of("ChatMute", shapes.ChatMuteData)),
    )
    @extend_schema(methods=["POST"], request=shapes.MuteSerializer, responses=Mute, tags=TAGS)
    @api_view(["GET", "POST"])
    @permission_classes([CanModerate])
    def mutes(request: Request) -> Response:
        return _mute(request) if request.method == "POST" else _mutes(request)

    @extend_schema(responses=Done, tags=TAGS)
    @api_view(["DELETE"])
    @permission_classes([CanModerate])
    def unmute(request: Request, mute_id: int) -> Response:
        return ModerationView().unmute_extract(request.scope, request.user, mute_id)
