from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import IsMember, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.residents.serializers.request.resident import SummarySerializer
from smly_apps.residents.serializers.response.schema import OccupancyData, SummaryData
from smly_apps.residents.views.flat import FlatOccupancyView

TAGS = ["units"]
CanView = has_permission(Perm.resident_view)
HistorySerializer = get_all_serializer("HistoryListSerializer", sort_fields={"startDate": "start_date"})


@SerializerValidations(serializer=HistorySerializer).validate
def _history(request: Request, flat_id: int) -> Response:
    return FlatOccupancyView().history_extract(request.params, request.scope, flat_id)


@SerializerValidations(serializer=SummarySerializer).validate
def _summary(request: Request) -> Response:
    return FlatOccupancyView().summary_extract(request.params, request.scope)


class FlatOccupancyController:
    @extend_schema(
        responses=envelope("FlatResidents", serializers.ListField(child=OccupancyData())), tags=TAGS
    )
    @api_view(["GET"])
    @permission_classes([IsMember])
    def residents(request: Request, flat_id: int) -> Response:
        return FlatOccupancyView().residents_extract(request.scope, request.user, flat_id)

    @extend_schema(
        parameters=SwaggerPage.get_all_parameters(("startDate",)),
        responses=envelope("FlatHistory", page_of("Occupancy", OccupancyData)),
        tags=TAGS,
    )
    @api_view(["GET"])
    @permission_classes([CanView])
    def history(request: Request, flat_id: int) -> Response:
        return _history(request, flat_id=flat_id)

    @extend_schema(
        parameters=[SummarySerializer],
        responses=envelope("OccupancySummary", serializers.ListField(child=SummaryData())),
        tags=TAGS,
    )
    @api_view(["GET"])
    @permission_classes([CanView])
    def summary(request: Request) -> Response:
        return _summary(request)
