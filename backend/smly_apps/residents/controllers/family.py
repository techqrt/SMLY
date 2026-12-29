from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.common.permissions import IsMember
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope
from smly_apps.residents.serializers.request.resident import AddFamilySerializer, UpdateFamilySerializer
from smly_apps.residents.serializers.response.schema import OccupancyData
from smly_apps.residents.views.family import FamilyView

TAGS = ["residents"]
MemberResponse = envelope("FamilyMember", OccupancyData())
MemberListResponse = envelope("FamilyMembers", serializers.ListField(child=OccupancyData()))


@SerializerValidations(serializer=AddFamilySerializer).validate
def _create(request: Request, resident_id: int) -> Response:
    return FamilyView().create_extract(request.params, request.scope, request.user, resident_id)


@SerializerValidations(serializer=UpdateFamilySerializer).validate
def _update(request: Request, occupancy_id: int) -> Response:
    return FamilyView().update_extract(request.params.changes, request.scope, request.user, occupancy_id)


class FamilyController:
    """Open to members; the view limits it to `resident.manage` or one's own family."""

    @extend_schema(methods=["GET"], responses=MemberListResponse, tags=TAGS)
    @extend_schema(
        methods=["POST"], request=AddFamilySerializer,
        responses=SwaggerPage.response(response=MemberResponse, status_code=201), tags=TAGS,
    )
    @api_view(["GET", "POST"])
    @permission_classes([IsMember])
    def collection(request: Request, resident_id: int) -> Response:
        if request.method == "POST":
            return _create(request, resident_id=resident_id)
        return FamilyView().get_all_extract(request.scope, request.user, resident_id)

    @extend_schema(methods=["PATCH"], request=UpdateFamilySerializer, responses=MemberResponse, tags=TAGS)
    @extend_schema(methods=["DELETE"], responses=envelope("FamilyMessage"), tags=TAGS)
    @api_view(["PATCH", "DELETE"])
    @permission_classes([IsMember])
    def detail(request: Request, occupancy_id: int) -> Response:
        if request.method == "PATCH":
            return _update(request, occupancy_id=occupancy_id)
        return FamilyView().delete_extract(request.scope, request.user, occupancy_id)
