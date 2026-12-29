"""Mounted under `api/v1/visitors/archive/`."""
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.archive.views import ArchiveView
from smly_apps.common.pagination import GetAll, GetAllSerializer
from smly_apps.common.permissions import has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of

TAGS = ["visitors"]
CanManage = has_permission(Perm.visitor_manage)
SORT = {"occurredAt": "occurred_at", "name": "name"}
FILTERS = {"kind": "kind__iexact", "plate": "plate__iexact", "flatNumber": "flat_number__iexact"}


class ArchiveListSerializer(GetAllSerializer):
    """One society at a time, so that each search is recorded against it."""

    sort_fields = SORT
    filter_fields = FILTERS
    society_id = serializers.IntegerField(min_value=1)

    def create(self, validated_data: dict) -> GetAll:
        society_id = validated_data.pop("society_id")
        params: GetAll = super().create(validated_data)
        params.society_id = society_id
        return params


class ArchivedData(serializers.Serializer):
    recordId = serializers.IntegerField()
    kind = serializers.CharField()
    sourceId = serializers.IntegerField()
    societyId = serializers.IntegerField()
    flatNumber = serializers.CharField()
    buildingName = serializers.CharField()
    name = serializers.CharField(allow_blank=True)
    phone = serializers.CharField(allow_blank=True)
    plate = serializers.CharField(allow_blank=True)
    occurredAt = serializers.DateTimeField()
    details = serializers.DictField()
    files = serializers.ListField(child=serializers.DictField())


@SerializerValidations(serializer=ArchiveListSerializer).validate
def _search(request: Request) -> Response:
    return ArchiveView().get_all_extract(request.params, request.scope, request.user, request.params.society_id)


class ArchiveController:
    @extend_schema(
        operation_id="visitors_archive_list",
        parameters=[*SwaggerPage.get_all_parameters(tuple(SORT), tuple(FILTERS)), ArchiveListSerializer],
        responses=envelope("ArchiveList", page_of("Archived", ArchivedData)), tags=TAGS,
    )
    @api_view(["GET"])
    @permission_classes([CanManage])
    def collection(request: Request) -> Response:
        return _search(request)

    @extend_schema(responses=envelope("ArchiveFileLink"), tags=TAGS)
    @api_view(["GET"])
    @permission_classes([CanManage])
    def file(request: Request, record_id: int, index: int) -> Response:
        return ArchiveView().link_extract(request.scope, request.user, record_id, index)
