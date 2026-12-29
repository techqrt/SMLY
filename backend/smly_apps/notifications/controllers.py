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
from smly_apps.notifications.views import AccountView, InboxView

TAGS = ["notifications"]
CanManage = has_permission(Perm.notification_manage)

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


@SerializerValidations(serializer=shapes.EmailAccountSerializer).validate
def _save_account(request: Request) -> Response:
    return AccountView().save_extract(request.params, request.scope, request.user)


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

    @extend_schema(request=None, responses=Done, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([IsMember])
    def mark_all_read(request: Request) -> Response:
        return InboxView().read_all_extract(request.scope, request.user)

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
    @extend_schema(methods=["POST"], request=shapes.EmailAccountSerializer, responses=Accounts, tags=TAGS)
    @api_view(["GET", "POST"])
    @permission_classes([CanManage])
    def accounts(request: Request) -> Response:
        return _save_account(request) if request.method == "POST" else _accounts(request)
