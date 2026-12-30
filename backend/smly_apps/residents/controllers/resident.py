from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.organizations.serializers.request.society import ConfirmSerializer
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.residents.serializers.request.resident import (
    AssignFlatSerializer,
    CreateResidentSerializer,
    LeaveFlatSerializer,
    TransferFlatSerializer,
    UpdateResidentSerializer,
)
from smly_apps.residents.serializers.response.schema import ResidentData
from smly_apps.residents.views.resident import ResidentView

TAGS = ["residents"]
CanView = has_permission(Perm.resident_view)
CanManage = has_permission(Perm.resident_manage)
SORT_FIELDS = {"name": "shown_name", "createdAt": "created_at"}
FILTER_FIELDS = {"societyId": "society_id__exact", "isActive": "is_active__exact"}
ListSerializer = get_all_serializer("ResidentListSerializer", SORT_FIELDS, FILTER_FIELDS)
ResidentResponse = envelope("Resident", ResidentData())


@SerializerValidations(serializer=ListSerializer).validate
def _get_all(request: Request) -> Response:
    return ResidentView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=CreateResidentSerializer).validate
def _create(request: Request) -> Response:
    return ResidentView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=UpdateResidentSerializer).validate
def _update(request: Request, resident_id: int) -> Response:
    return ResidentView().update_extract(request.params.changes, request.scope, request.user, resident_id)


@SerializerValidations(serializer=ConfirmSerializer).validate
def _delete(request: Request, resident_id: int) -> Response:
    return ResidentView().delete_extract(request.params.confirm, request.scope, request.user, resident_id)


@SerializerValidations(serializer=AssignFlatSerializer).validate
def _assign(request: Request, resident_id: int) -> Response:
    return ResidentView().assign_extract(request.params, request.scope, request.user, resident_id)


@SerializerValidations(serializer=TransferFlatSerializer).validate
def _transfer(request: Request, resident_id: int) -> Response:
    return ResidentView().transfer_extract(request.params, request.scope, request.user, resident_id)


@SerializerValidations(serializer=LeaveFlatSerializer).validate
def _leave(request: Request, resident_id: int) -> Response:
    return ResidentView().leave_extract(request.params, request.scope, request.user, resident_id)


class ResidentController:
    @extend_schema(
        methods=["GET"],
        operation_id="users_residents_list",
        parameters=SwaggerPage.get_all_parameters(tuple(SORT_FIELDS), tuple(FILTER_FIELDS)),
        responses=envelope("Residents", page_of("Resident", ResidentData)),
        tags=TAGS,
    )
    @extend_schema(
        methods=["POST"], request=CreateResidentSerializer,
        responses=SwaggerPage.response(response=ResidentResponse, status_code=201), tags=TAGS,
    )
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanView, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create(request) if request.method == "POST" else _get_all(request)

    @extend_schema(methods=["GET"], responses=ResidentResponse, tags=TAGS)
    @extend_schema(methods=["PATCH"], request=UpdateResidentSerializer, responses=ResidentResponse, tags=TAGS)
    @extend_schema(
        methods=["DELETE"], parameters=[OpenApiParameter("confirm", bool)],
        responses=envelope("ResidentMessage"), tags=TAGS,
    )
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([by_method(GET=CanView, PATCH=CanManage, DELETE=CanManage)])
    def detail(request: Request, resident_id: int) -> Response:
        if request.method == "PATCH":
            return _update(request, resident_id=resident_id)
        if request.method == "DELETE":
            return _delete(request, resident_id=resident_id)
        return ResidentView().get_extract(request.scope, resident_id)

    @extend_schema(request=AssignFlatSerializer, responses=ResidentResponse, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def assign_flat(request: Request, resident_id: int) -> Response:
        return _assign(request, resident_id=resident_id)

    @extend_schema(request=TransferFlatSerializer, responses=ResidentResponse, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def transfer_flat(request: Request, resident_id: int) -> Response:
        return _transfer(request, resident_id=resident_id)

    @extend_schema(request=LeaveFlatSerializer, responses=ResidentResponse, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def leave_flat(request: Request, resident_id: int) -> Response:
        return _leave(request, resident_id=resident_id)
