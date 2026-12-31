from django.http import Http404
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.common.permissions import IsMember, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.notifications import serializers as shapes
from smly_apps.notifications.broadcasts import BroadcastView
from smly_apps.notifications.sos import SosView
from smly_apps.notifications.template_views import TemplateView
from smly_apps.notifications.views import AccountView, InboxView

TAGS = ["notifications"]
CanManage = has_permission(Perm.notification_manage)
CanBroadcast = has_permission(Perm.notification_broadcast)
CanAlert = has_permission(Perm.notification_emergency)
CanPlatform = has_permission(Perm.organization_manage)

One = envelope("Notification", shapes.NotificationData())
Done = envelope("NotificationDone")
Unread = envelope("NotificationUnread", shapes.UnreadData())
Preferences = envelope("NotificationPreferences", shapes.PreferenceData(many=True))
Accounts = envelope("ChannelAccounts", shapes.ChannelAccountData(many=True))


@SerializerValidations(serializer=shapes.NotificationList).validate
def _list(request: Request) -> Response:
    return InboxView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=shapes.PreferenceSerializer).validate
def _prefer(request: Request) -> Response:
    return InboxView().set_preference_extract(request.params, request.user)


@SerializerValidations(serializer=shapes.AccountQuerySerializer).validate
def _accounts(request: Request) -> Response:
    return AccountView().get_extract(request.scope, request.params["society_id"])


@SerializerValidations(serializer=shapes.SocietySenderSerializer).validate
def _save_account(request: Request) -> Response:
    return AccountView().save_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=shapes.PlatformSenderSerializer).validate
def _save_platform(request: Request) -> Response:
    organization_id = next(iter(request.scope.grants)).organization_id
    return AccountView().platform_save_extract(request.params, organization_id, request.user)


@SerializerValidations(serializer=shapes.AccountTestSerializer).validate
def _test_account(request: Request) -> Response:
    params = request.params
    if params["society_id"] not in request.scope.society_ids:
        raise Http404
    return AccountView().test_extract(params["channel"], params["society_id"], request.user)


@SerializerValidations(serializer=shapes.PlatformTestSerializer).validate
def _test_platform(request: Request) -> Response:
    return AccountView().test_extract(request.params["channel"], None, request.user)


@SerializerValidations(serializer=shapes.ReadAllSerializer).validate
def _read_all(request: Request) -> Response:
    return InboxView().read_all_extract(request.scope, request.user, request.params["up_to"])


@SerializerValidations(serializer=shapes.WithdrawSerializer).validate
def _withdraw(request: Request, broadcast_id: int) -> Response:
    return BroadcastView().withdraw_extract(request.params, request.scope, request.user, broadcast_id)


@SerializerValidations(serializer=shapes.BroadcastList).validate
def _broadcasts(request: Request) -> Response:
    return BroadcastView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=shapes.BroadcastSerializer).validate
def _broadcast(request: Request) -> Response:
    return BroadcastView().send_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=shapes.EmergencySerializer).validate
def _emergency(request: Request) -> Response:
    return BroadcastView().send_extract(request.params, request.scope, request.user, urgent=True)


@SerializerValidations(serializer=shapes.SosSerializer).validate
def _sos(request: Request) -> Response:
    return SosView().raise_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=shapes.AccountQuerySerializer).validate
def _templates(request: Request) -> Response:
    return TemplateView().get_all_extract(request.scope, request.params["society_id"])


@SerializerValidations(serializer=shapes.TemplateSerializer).validate
def _create_template(request: Request) -> Response:
    return TemplateView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=shapes.UpdateTemplateSerializer).validate
def _update_template(request: Request, template_id: int) -> Response:
    return TemplateView().update_extract(request.params.changes, request.scope, request.user, template_id)


Sent = envelope("Broadcast", shapes.BroadcastData())
Template = envelope("NotificationTemplate", shapes.TemplateData())


class BroadcastController:
    @extend_schema(
        methods=["GET"], operation_id="notifications_broadcast_list",
        parameters=SwaggerPage.get_all_parameters(tuple(shapes.SORT), tuple(shapes.BROADCAST_FILTERS)),
        responses=envelope("BroadcastList", page_of("Broadcast", shapes.BroadcastData)), tags=TAGS,
    )
    @extend_schema(methods=["POST"], request=shapes.BroadcastSerializer, responses=Sent, tags=TAGS)
    @api_view(["GET", "POST"])
    @permission_classes([CanBroadcast])
    def collection(request: Request) -> Response:
        return _broadcast(request) if request.method == "POST" else _broadcasts(request)

    @extend_schema(request=shapes.WithdrawSerializer, responses=Sent, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([has_permission(Perm.notification_broadcast, Perm.notification_emergency)])
    def withdraw(request: Request, broadcast_id: int) -> Response:
        return _withdraw(request, broadcast_id=broadcast_id)

    @extend_schema(request=shapes.EmergencySerializer, responses=Sent, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([CanAlert])
    def emergency(request: Request) -> Response:
        return _emergency(request)

    @extend_schema(request=shapes.SosSerializer, responses=envelope("Sos", shapes.SosData()), tags=TAGS)
    @api_view(["POST"])
    @permission_classes([IsMember])
    def sos(request: Request) -> Response:
        return _sos(request)


class TemplateController:
    @extend_schema(
        methods=["GET"], parameters=[shapes.AccountQuerySerializer],
        responses=envelope("NotificationTemplates", shapes.TemplateData(many=True)), tags=TAGS,
    )
    @extend_schema(methods=["POST"], request=shapes.TemplateSerializer, responses=Template, tags=TAGS)
    @api_view(["GET", "POST"])
    @permission_classes([CanManage])
    def collection(request: Request) -> Response:
        return _create_template(request) if request.method == "POST" else _templates(request)

    @extend_schema(methods=["PATCH"], request=shapes.UpdateTemplateSerializer, responses=Template, tags=TAGS)
    @extend_schema(methods=["DELETE"], responses=Template, tags=TAGS)
    @api_view(["PATCH", "DELETE"])
    @permission_classes([CanManage])
    def detail(request: Request, template_id: int) -> Response:
        if request.method == "DELETE":
            return TemplateView().update_extract(
                {"is_active": False}, request.scope, request.user, template_id
            )
        return _update_template(request, template_id=template_id)


class NotificationController:
    @extend_schema(
        operation_id="notifications_list",
        parameters=SwaggerPage.get_all_parameters(tuple(shapes.SORT), tuple(shapes.FILTERS)),
        responses=envelope("NotificationList", page_of("Notification", shapes.NotificationData)), tags=TAGS,
    )
    @api_view(["GET"])
    @permission_classes([IsMember])
    def collection(request: Request) -> Response:
        return _list(request)

    @extend_schema(methods=["GET"], responses=One, tags=TAGS)
    @extend_schema(methods=["DELETE"], responses=Done, tags=TAGS)
    @api_view(["GET", "DELETE"])
    @permission_classes([IsMember])
    def detail(request: Request, notification_id: int) -> Response:
        if request.method == "DELETE":
            return InboxView().remove_extract(request.scope, request.user, notification_id)
        return InboxView().get_extract(request.scope, request.user, notification_id)

    @extend_schema(request=None, responses=Done, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([IsMember])
    def read(request: Request, notification_id: int) -> Response:
        return InboxView().read_extract(request.scope, request.user, notification_id)

    @extend_schema(request=shapes.ReadAllSerializer, responses=Done, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([IsMember])
    def mark_all_read(request: Request) -> Response:
        return _read_all(request)

    @extend_schema(request=shapes.AccountTestSerializer, responses=envelope("ChannelAccountTest"), tags=TAGS)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def test_account(request: Request) -> Response:
        return _test_account(request)

    @extend_schema(request=shapes.PlatformTestSerializer, responses=envelope("PlatformAccountTest"), tags=TAGS)
    @api_view(["POST"])
    @permission_classes([CanPlatform])
    def test_platform(request: Request) -> Response:
        return _test_platform(request)

    @extend_schema(responses=Unread, tags=TAGS)
    @api_view(["GET"])
    @permission_classes([IsMember])
    def unread_count(request: Request) -> Response:
        return InboxView().unread_extract(request.scope, request.user)

    @extend_schema(methods=["GET"], responses=Preferences, tags=TAGS)
    @extend_schema(methods=["PATCH"], request=shapes.PreferenceSerializer, responses=Preferences, tags=TAGS)
    @api_view(["GET", "PATCH"])
    @permission_classes([IsAuthenticated])
    def preferences(request: Request) -> Response:
        if request.method == "PATCH":
            return _prefer(request)
        return InboxView().preferences_extract(request.user)

    @extend_schema(
        methods=["GET"], parameters=[shapes.AccountQuerySerializer], responses=Accounts, tags=TAGS
    )
    @extend_schema(methods=["POST"], request=shapes.SocietySenderSerializer, responses=Accounts, tags=TAGS)
    @api_view(["GET", "POST"])
    @permission_classes([CanManage])
    def accounts(request: Request) -> Response:
        return _save_account(request) if request.method == "POST" else _accounts(request)

    @extend_schema(methods=["GET"], responses=Accounts, tags=TAGS)
    @extend_schema(methods=["POST"], request=shapes.PlatformSenderSerializer, responses=Accounts, tags=TAGS)
    @api_view(["GET", "POST"])
    @permission_classes([CanPlatform])
    def platform_accounts(request: Request) -> Response:
        if request.method == "POST":
            return _save_platform(request)
        return AccountView().platform_get_extract()
