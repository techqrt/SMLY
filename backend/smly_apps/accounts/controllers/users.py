from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.accounts.serializers.request.users import CreateUserSerializer, UpdateUserSerializer
from smly_apps.accounts.views.users import UsersView
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.organizations.serializers.request.society import ConfirmSerializer

TAGS = ["users"]
CanView = has_permission(Perm.user_view)
CanEdit = has_permission(Perm.user_edit, Perm.user_manage)
CanManage = has_permission(Perm.user_manage)
SORT_FIELDS = {"name": "name", "createdAt": "created_at"}
FILTER_FIELDS = {"isActive": "is_active__exact"}
ListSerializer = get_all_serializer("UserListSerializer", SORT_FIELDS, FILTER_FIELDS)


class AccountData(serializers.Serializer):
    userId = serializers.IntegerField()
    name = serializers.CharField()
    phone = serializers.CharField(allow_null=True)
    email = serializers.CharField(allow_null=True)
    isActive = serializers.BooleanField()
    createdAt = serializers.DateTimeField()


AccountResponse = envelope("Account", AccountData())


@SerializerValidations(serializer=ListSerializer).validate
def _get_all(request: Request) -> Response:
    return UsersView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=CreateUserSerializer).validate
def _create(request: Request) -> Response:
    return UsersView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=UpdateUserSerializer).validate
def _update(request: Request, user_id: int) -> Response:
    return UsersView().update_extract(request.params.changes, request.scope, request.user, user_id)


@SerializerValidations(serializer=ConfirmSerializer).validate
def _delete(request: Request, user_id: int) -> Response:
    return UsersView().delete_extract(request.params.confirm, request.scope, request.user, user_id)


class UsersController:
    @extend_schema(
        methods=["GET"],
        operation_id="users_accounts_list",
        parameters=SwaggerPage.get_all_parameters(tuple(SORT_FIELDS), tuple(FILTER_FIELDS)),
        responses=envelope("Accounts", page_of("Account", AccountData)),
        tags=TAGS,
    )
    @extend_schema(
        methods=["POST"], request=CreateUserSerializer,
        responses=SwaggerPage.response(response=AccountResponse, status_code=201), tags=TAGS,
    )
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanView, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create(request) if request.method == "POST" else _get_all(request)

    @extend_schema(methods=["GET"], responses=AccountResponse, tags=TAGS)
    @extend_schema(methods=["PATCH"], request=UpdateUserSerializer, responses=AccountResponse, tags=TAGS)
    @extend_schema(
        methods=["DELETE"], parameters=[OpenApiParameter("confirm", bool)],
        responses=envelope("AccountMessage"), tags=TAGS,
    )
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([by_method(GET=CanView, PATCH=CanEdit, DELETE=CanManage)])
    def detail(request: Request, user_id: int) -> Response:
        if request.method == "PATCH":
            return _update(request, user_id=user_id)
        if request.method == "DELETE":
            return _delete(request, user_id=user_id)
        return UsersView().get_extract(request.scope, user_id)
