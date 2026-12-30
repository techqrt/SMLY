from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import IsMember, by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.organizations.serializers.request.organization import UpdateSettingsSerializer
from smly_apps.organizations.serializers.request.society import (
    ConfirmSerializer,
    CreateSocietySerializer,
    UpdateSocietySerializer,
)
from smly_apps.organizations.serializers.response.schema import SettingsData, SocietyData
from smly_apps.organizations.views.society import SocietyView

TAGS = ["societies"]
CONFIRM = OpenApiParameter("confirm", bool)
CanCreate = has_permission(Perm.society_create)
CanManage = has_permission(Perm.society_manage)
CanDeactivate = has_permission(Perm.society_deactivate)
CanEdit = has_permission(Perm.society_manage, Perm.society_update_contact)
CanManageSettings = has_permission(Perm.society_settings_manage)
SORT_FIELDS = {"name": "name", "code": "code", "createdAt": "created_at"}
FILTER_FIELDS = {"city": "city", "state": "state", "isActive": "is_active__exact"}
ListSerializer = get_all_serializer("SocietyListSerializer", sort_fields=SORT_FIELDS, filter_fields=FILTER_FIELDS)
SocietyResponse = envelope("Society", SocietyData())
SettingsResponse = envelope("SocietySettings", SettingsData())
MessageResponse = envelope("SocietyMessage")
SocietyListResponse = envelope("Societies", page_of("Society", SocietyData))


def _list_schema(operation_id: str):
    return extend_schema(
        methods=["GET"],
        operation_id=operation_id,
        parameters=SwaggerPage.get_all_parameters(tuple(SORT_FIELDS), tuple(FILTER_FIELDS)),
        responses=SocietyListResponse,
        tags=TAGS,
    )


CreateSchema = extend_schema(
    methods=["POST"], request=CreateSocietySerializer,
    responses=SwaggerPage.response(response=SocietyResponse, status_code=201), tags=TAGS,
)


@SerializerValidations(serializer=ListSerializer).validate
def _get_all(request: Request) -> Response:
    return SocietyView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=CreateSocietySerializer).validate
def _create(request: Request) -> Response:
    return SocietyView().create_extract(request.params.fields, request.scope, request.user)


@SerializerValidations(serializer=UpdateSocietySerializer).validate
def _update(request: Request, society_id: int) -> Response:
    return SocietyView().update_extract(request.params.changes, request.scope, request.user, society_id)


@SerializerValidations(serializer=UpdateSettingsSerializer).validate
def _update_settings(request: Request, society_id: int) -> Response:
    return SocietyView().update_settings_extract(request.params.changes, request.scope, request.user, society_id)


@SerializerValidations(serializer=ConfirmSerializer).validate
def _delete(request: Request, society_id: int) -> Response:
    return SocietyView().delete_extract(request.params.confirm, request.scope, request.user, society_id)


def _collection(request: Request) -> Response:
    return _create(request) if request.method == "POST" else _get_all(request)


def _detail(request: Request, society_id: int) -> Response:
    if request.method == "PATCH":
        return _update(request, society_id=society_id)
    if request.method == "DELETE":
        return _delete(request, society_id=society_id)
    return SocietyView().get_extract(request.scope, society_id)


def _detail_schema(func):
    func = extend_schema(methods=["GET"], responses=SocietyResponse, tags=TAGS)(func)
    func = extend_schema(methods=["PATCH"], request=UpdateSocietySerializer, responses=SocietyResponse, tags=TAGS)(func)
    return extend_schema(
        methods=["DELETE"], parameters=[CONFIRM], responses=MessageResponse, tags=TAGS
    )(func)


class SocietyController:
    """`societies/`, for anyone who belongs to a society."""

    @_list_schema("societies_list")
    @CreateSchema
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=IsMember, POST=CanCreate)])
    def collection(request: Request) -> Response:
        return _collection(request)

    @_detail_schema
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([by_method(GET=IsMember, PATCH=CanEdit, DELETE=CanDeactivate)])
    def detail(request: Request, society_id: int) -> Response:
        return _detail(request, society_id)

    @extend_schema(methods=["GET"], responses=SettingsResponse, tags=TAGS)
    @extend_schema(methods=["PATCH"], request=UpdateSettingsSerializer, responses=SettingsResponse, tags=TAGS)
    @api_view(["GET", "PATCH"])
    @permission_classes([CanManageSettings])
    def settings(request: Request, society_id: int) -> Response:
        if request.method == "PATCH":
            return _update_settings(request, society_id=society_id)
        return SocietyView().get_settings_extract(request.scope, society_id)


class SuperAdminSocietyController:
    """`super-admin/societies/`, the same actions for the RWP admin only."""

    @_list_schema("super_admin_societies_list")
    @CreateSchema
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanManage, POST=CanCreate)])
    def collection(request: Request) -> Response:
        return _collection(request)

    @_detail_schema
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([by_method(GET=CanManage, PATCH=CanManage, DELETE=CanDeactivate)])
    def detail(request: Request, society_id: int) -> Response:
        return _detail(request, society_id)
