from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.access.serializers.request.role import (
    CreateRoleSerializer,
    SetPermissionsSerializer,
    UpdateRoleSerializer,
)
from smly_apps.access.serializers.response.schema import PermissionItem, RoleData
from smly_apps.access.views.permission import PermissionView
from smly_apps.access.views.role import RoleView
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of

TAGS = ["system"]
CanView = has_permission(Perm.role_view)
CanManage = has_permission(Perm.role_manage)
ROLE_SORT = {"name": "name", "code": "code", "createdAt": "created_at"}
ROLE_FILTER = {"level": "level", "isSystem": "is_system__exact", "isActive": "is_active__exact"}
PERMISSION_FILTER = {"module": "module", "level": "level"}
RoleListSerializer = get_all_serializer("RoleListSerializer", sort_fields=ROLE_SORT, filter_fields=ROLE_FILTER)
PermissionListSerializer = get_all_serializer("PermissionListSerializer", filter_fields=PERMISSION_FILTER)
RoleResponse = envelope("Role", RoleData())


@SerializerValidations(serializer=RoleListSerializer).validate
def _get_all(request: Request) -> Response:
    return RoleView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=CreateRoleSerializer).validate
def _create(request: Request) -> Response:
    return RoleView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=UpdateRoleSerializer).validate
def _update(request: Request, role_id: int) -> Response:
    return RoleView().update_extract(request.params.changes, request.scope, request.user, role_id)


class RoleController:
    @extend_schema(
        methods=["GET"],
        operation_id="system_roles_list",
        parameters=SwaggerPage.get_all_parameters(tuple(ROLE_SORT), tuple(ROLE_FILTER)),
        responses=envelope("Roles_list", page_of("Role", RoleData)),
        tags=TAGS,
    )
    @extend_schema(
        methods=["POST"], request=CreateRoleSerializer,
        responses=SwaggerPage.response(response=RoleResponse, status_code=201), tags=TAGS,
    )
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanView, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create(request) if request.method == "POST" else _get_all(request)

    @extend_schema(methods=["GET"], responses=RoleResponse, tags=TAGS)
    @extend_schema(methods=["PATCH"], request=UpdateRoleSerializer, responses=RoleResponse, tags=TAGS)
    @extend_schema(methods=["DELETE"], responses=envelope("RoleMessage"), tags=TAGS)
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([by_method(GET=CanView, PATCH=CanManage, DELETE=CanManage)])
    def detail(request: Request, role_id: int) -> Response:
        if request.method == "PATCH":
            return _update(request, role_id=role_id)
        if request.method == "DELETE":
            return RoleView().delete_extract(request.scope, request.user, role_id)
        return RoleView().get_extract(request.scope, role_id)

    @extend_schema(request=SetPermissionsSerializer, responses=RoleResponse, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([CanManage])
    @SerializerValidations(serializer=SetPermissionsSerializer).validate
    def set_permissions(request: Request, role_id: int) -> Response:
        return RoleView().set_permissions_extract(request.params.codes, request.scope, request.user, role_id)


class PermissionController:
    @extend_schema(
        operation_id="system_permissions_list",
        parameters=SwaggerPage.get_all_parameters((), tuple(PERMISSION_FILTER)),
        responses=envelope("PermissionCatalogue", page_of("PermissionItem", PermissionItem)),
        tags=TAGS,
    )
    @api_view(["GET"])
    @permission_classes([CanView])
    @SerializerValidations(serializer=PermissionListSerializer).validate
    def get_all(request: Request) -> Response:
        return PermissionView().get_all_extract(request.params)
