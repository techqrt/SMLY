from django.http import FileResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    parser_classes,
    permission_classes,
)
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.common.permissions import IsMember, by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.meetings import serializers as shapes
from smly_apps.meetings.views import MeetingFileView, MeetingView

TAGS = ["meetings"]
CanRun = has_permission(Perm.meeting_manage)

One = envelope("Meeting", shapes.MeetingData())
FileSaved = envelope("MeetingFile", shapes.MeetingFileData())
Link = envelope("MeetingFileLink", shapes.MeetingLinkData())
Removed = envelope("MeetingFileRemoved")


@SerializerValidations(serializer=shapes.MeetingList).validate
def _list(request: Request) -> Response:
    return MeetingView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=shapes.CreateMeetingSerializer).validate
def _create(request: Request) -> Response:
    return MeetingView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=shapes.UpdateMeetingSerializer).validate
def _update(request: Request, meeting_id: int) -> Response:
    return MeetingView().update_extract(request.params.changes, request.scope, request.user, meeting_id)


@SerializerValidations(serializer=shapes.MinutesSerializer).validate
def _minutes(request: Request, meeting_id: int) -> Response:
    return MeetingView().minutes_extract(request.params, request.scope, request.user, meeting_id)


@SerializerValidations(serializer=shapes.AmendmentSerializer).validate
def _amend(request: Request, meeting_id: int) -> Response:
    return MeetingView().amend_extract(request.params, request.scope, request.user, meeting_id)


@SerializerValidations(serializer=shapes.UploadSerializer).validate
def _upload(request: Request, meeting_id: int) -> Response:
    return MeetingFileView().add_extract(request.params["file"], request.scope, request.user, meeting_id)


class MeetingController:
    @extend_schema(
        methods=["GET"], operation_id="meetings_list",
        parameters=SwaggerPage.get_all_parameters(tuple(shapes.SORT), tuple(shapes.FILTERS)),
        responses=envelope("MeetingList", page_of("Meeting", shapes.MeetingRowData)), tags=TAGS,
    )
    @extend_schema(methods=["POST"], request=shapes.CreateMeetingSerializer, responses=One, tags=TAGS)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=IsMember, POST=CanRun)])
    def collection(request: Request) -> Response:
        return _create(request) if request.method == "POST" else _list(request)

    @extend_schema(methods=["GET"], responses=One, tags=TAGS)
    @extend_schema(methods=["PATCH"], request=shapes.UpdateMeetingSerializer, responses=One, tags=TAGS)
    @extend_schema(methods=["DELETE"], responses=One, tags=TAGS)
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([by_method(GET=IsMember, PATCH=CanRun, DELETE=CanRun)])
    def detail(request: Request, meeting_id: int) -> Response:
        if request.method == "PATCH":
            return _update(request, meeting_id=meeting_id)
        if request.method == "DELETE":
            return MeetingView().cancel_extract(request.scope, request.user, meeting_id)
        return MeetingView().get_extract(request.scope, request.user, meeting_id)

    @extend_schema(request=shapes.MinutesSerializer, responses=One, tags=TAGS)
    @api_view(["PUT"])
    @permission_classes([CanRun])
    def minutes(request: Request, meeting_id: int) -> Response:
        return _minutes(request, meeting_id=meeting_id)

    @extend_schema(request=None, responses=One, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([CanRun])
    def publish(request: Request, meeting_id: int) -> Response:
        return MeetingView().publish_extract(request.scope, request.user, meeting_id)

    @extend_schema(request=shapes.AmendmentSerializer, responses=One, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([CanRun])
    def amend(request: Request, meeting_id: int) -> Response:
        return _amend(request, meeting_id=meeting_id)


class MeetingFileController:
    @extend_schema(request={"multipart/form-data": shapes.UploadSerializer}, responses=FileSaved, tags=TAGS)
    @api_view(["POST"])
    @parser_classes([MultiPartParser])
    @permission_classes([CanRun])
    def upload(request: Request, meeting_id: int) -> Response:
        return _upload(request, meeting_id=meeting_id)

    @extend_schema(methods=["GET"], responses=Link, tags=TAGS)
    @extend_schema(methods=["DELETE"], responses=Removed, tags=TAGS)
    @api_view(["GET", "DELETE"])
    @permission_classes([by_method(GET=IsMember, DELETE=CanRun)])
    def detail(request: Request, meeting_id: int, file_id: int) -> Response:
        if request.method == "DELETE":
            return MeetingFileView().remove_extract(request.scope, request.user, meeting_id, file_id)
        return MeetingFileView().link_extract(request.scope, request.user, meeting_id, file_id)

    @extend_schema(responses={(200, "application/octet-stream"): OpenApiTypes.BINARY}, tags=TAGS)
    @api_view(["GET"])
    @authentication_classes([])
    @permission_classes([AllowAny])
    def download(request: Request, token: str) -> FileResponse:
        """The signed token is the permission; access is checked again when it is used."""
        return MeetingFileView().download_extract(token)
