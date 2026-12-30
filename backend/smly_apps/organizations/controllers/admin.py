from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.organizations.serializers.request.admin import AdminStatusSerializer, CreateAdminSerializer
from smly_apps.organizations.serializers.request.society import ConfirmSerializer
from smly_apps.organizations.serializers.response.schema import AdminData
from smly_apps.organizations.views.admin import AdminView

TAGS = ["super-admin"]
CanManageAdmins = has_permission(Perm.admin_manage)
SORT_FIELDS = {"name": "user__name", "societyName": "society__name", "createdAt": "created_at"}
FILTER_FIELDS = {"societyId": "society_id__exact", "roleId": "role_id__exact", "isActive": "is_active__exact"}
ListSerializer = get_all_serializer("AdminListSerializer", sort_fields=SORT_FIELDS, filter_fields=FILTER_FIELDS)
AdminResponse = envelope("Admin", AdminData())


@SerializerValidations(serializer=ListSerializer).validate
def _get_all(request: Request) -> Response:
    return AdminView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=CreateAdminSerializer).validate
def _create(request: Request) -> Response:
    return AdminView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=AdminStatusSerializer).validate
def _set_status(request: Request, admin_id: int) -> Response:
    params = request.params
    return AdminView().status_extract(params.is_active, params.confirm, request.scope, request.user, admin_id)


@SerializerValidations(serializer=ConfirmSerializer).validate
def _remove(request: Request, admin_id: int) -> Response:
    return AdminView().status_extract(False, request.params.confirm, request.scope, request.user, admin_id)


class AdminController:
    @extend_schema(
        methods=["GET"],
        operation_id="super_admin_admins_list",
        parameters=SwaggerPage.get_all_parameters(tuple(SORT_FIELDS), tuple(FILTER_FIELDS)),
        responses=envelope("Admins", page_of("Admin", AdminData)),
        tags=TAGS,
    )
    @extend_schema(
        methods=["POST"], request=CreateAdminSerializer,
        responses=SwaggerPage.response(response=AdminResponse, status_code=201), tags=TAGS,
    )
    @api_view(["GET", "POST"])
    @permission_classes([CanManageAdmins])
    def collection(request: Request) -> Response:
        return _create(request) if request.method == "POST" else _get_all(request)

    @extend_schema(methods=["GET"], responses=AdminResponse, tags=TAGS)
    @extend_schema(methods=["PATCH"], request=AdminStatusSerializer, responses=AdminResponse, tags=TAGS)
    @extend_schema(methods=["DELETE"], parameters=[OpenApiParameter("confirm", bool)],
                   responses=envelope("AdminMessage"), tags=TAGS)
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([CanManageAdmins])
    def detail(request: Request, admin_id: int) -> Response:
        if request.method == "PATCH":
            return _set_status(request, admin_id=admin_id)
        if request.method == "DELETE":
            return _remove(request, admin_id=admin_id)
        return AdminView().get_extract(request.scope, admin_id)
