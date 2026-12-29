from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.staff.serializers.request.staff import (
    CreateStaffSerializer,
    NewStaffSerializer,
    UpdateStaffSerializer,
)
from smly_apps.staff.serializers.response.schema import StaffData
from smly_apps.staff.views.staff import StaffView

TAGS = ["staff"]
CanView = has_permission(Perm.staff_view)
CanManage = has_permission(Perm.staff_manage)
SORT_FIELDS = {"name": "name", "joinedOn": "joined_on"}
FILTER_FIELDS = {"societyId": "society_id__exact", "staffType": "staff_type", "hasLeft": "left_on__isnull"}
ListSerializer = get_all_serializer("StaffListSerializer", SORT_FIELDS, FILTER_FIELDS)
StaffResponse = envelope("Staff", StaffData())
ListResponse = envelope("StaffList", page_of("Staff", StaffData))


def _list_schema(operation_id: str):
    return extend_schema(
        methods=["GET"],
        operation_id=operation_id,
        parameters=SwaggerPage.get_all_parameters(tuple(SORT_FIELDS), tuple(FILTER_FIELDS)),
        responses=ListResponse,
        tags=TAGS,
    )


def _create_schema(serializer: type):
    return extend_schema(
        methods=["POST"], request=serializer,
        responses=SwaggerPage.response(response=StaffResponse, status_code=201), tags=TAGS,
    )


@SerializerValidations(serializer=ListSerializer).validate
def _get_all(request: Request, society_id: int | None = None) -> Response:
    return StaffView().get_all_extract(request.params, request.scope, society_id)


@SerializerValidations(serializer=CreateStaffSerializer).validate
def _create(request: Request) -> Response:
    return StaffView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=NewStaffSerializer).validate
def _create_in_society(request: Request, society_id: int) -> Response:
    return StaffView().create_extract(request.params, request.scope, request.user, society_id)


@SerializerValidations(serializer=UpdateStaffSerializer).validate
def _update(request: Request, staff_id: int) -> Response:
    return StaffView().update_extract(request.params.changes, request.scope, request.user, staff_id)


class StaffController:
    @_list_schema("users_staff_list")
    @_create_schema(CreateStaffSerializer)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanView, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create(request) if request.method == "POST" else _get_all(request)

    @extend_schema(methods=["GET"], responses=StaffResponse, tags=TAGS)
    @extend_schema(methods=["PATCH"], request=UpdateStaffSerializer, responses=StaffResponse, tags=TAGS)
    @extend_schema(methods=["DELETE"], responses=envelope("StaffMessage"), tags=TAGS)
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([by_method(GET=CanView, PATCH=CanManage, DELETE=CanManage)])
    def detail(request: Request, staff_id: int) -> Response:
        if request.method == "PATCH":
            return _update(request, staff_id=staff_id)
        if request.method == "DELETE":
            return StaffView().delete_extract(request.scope, request.user, staff_id)
        return StaffView().get_extract(request.scope, staff_id)

    @_list_schema("societies_staff_list")
    @_create_schema(NewStaffSerializer)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanView, POST=CanManage)])
    def of_society(request: Request, society_id: int) -> Response:
        if request.method == "POST":
            return _create_in_society(request, society_id=society_id)
        return _get_all(request, society_id=society_id)
