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
from smly_apps.attendance import serializers as shapes
from smly_apps.attendance.views.files import WorkerPhotoView
from smly_apps.attendance.views.staff import StaffAttendanceView
from smly_apps.attendance.views.workers import WorkerView
from smly_apps.common.permissions import IsMember, by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of

TAGS = ["attendance"]
CanMarkStaff = has_permission(Perm.attendance_record, Perm.attendance_manage)
CanRunGate = has_permission(Perm.attendance_record)
CanCorrect = has_permission(Perm.attendance_manage)

Attendance = envelope("StaffAttendance", shapes.AttendanceData())
Roster = envelope("StaffRoster", shapes.RosterData(many=True))
Worker = envelope("DomesticWorker", shapes.WorkerData())
Removed = envelope("DomesticWorkerRemoved", shapes.RemovedData())
Entry = envelope("WorkerEntry", shapes.WorkerEntryData())
Saved = envelope("WorkerPhotoSaved", shapes.HasPhotoData())
Link = envelope("WorkerPhotoLink", shapes.PhotoLinkData())


def _list_schema(operation_id: str, name: str, item, sort: dict, filters: dict):
    return extend_schema(
        methods=["GET"], operation_id=operation_id, tags=TAGS,
        parameters=SwaggerPage.get_all_parameters(tuple(sort), tuple(filters)),
        responses=envelope(f"{name}List", page_of(name, item)),
    )


@SerializerValidations(serializer=shapes.RosterQuerySerializer).validate
def _roster(request: Request) -> Response:
    return StaffAttendanceView().roster_extract(request.scope, request.params["society_id"])


@SerializerValidations(serializer=shapes.StaffList).validate
def _attendance(request: Request) -> Response:
    return StaffAttendanceView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=shapes.MarkInSerializer).validate
def _mark_in(request: Request) -> Response:
    return StaffAttendanceView().mark_in_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=shapes.CheckOutSerializer).validate
def _mark_out(request: Request, attendance_id: int) -> Response:
    return StaffAttendanceView().mark_out_extract(request.params, request.scope, request.user, attendance_id)


@SerializerValidations(serializer=shapes.CorrectAttendanceSerializer).validate
def _correct(request: Request, attendance_id: int) -> Response:
    return StaffAttendanceView().correct_extract(
        request.params.changes, request.scope, request.user, attendance_id
    )


@SerializerValidations(serializer=shapes.CheckOutSerializer).validate
def _worker_out(request: Request, worker_id: int) -> Response:
    return WorkerView().check_out_extract(request.params, request.scope, request.user, worker_id)


@SerializerValidations(serializer=shapes.UpdateWorkerSerializer).validate
def _edit_worker(request: Request, worker_id: int) -> Response:
    return WorkerView().edit_extract(request.params.changes, request.scope, request.user, worker_id)


@SerializerValidations(serializer=shapes.WorkerList).validate
def _workers(request: Request) -> Response:
    return WorkerView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=shapes.AddWorkerSerializer).validate
def _add_worker(request: Request) -> Response:
    return WorkerView().add_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=shapes.RemoveWorkerSerializer).validate
def _remove_worker(request: Request, worker_id: int) -> Response:
    return WorkerView().remove_extract(request.params, request.scope, request.user, worker_id)


@SerializerValidations(serializer=shapes.BlockWorkerSerializer).validate
def _block(request: Request, worker_id: int) -> Response:
    return WorkerView().block_extract(request.params, request.scope, request.user, worker_id, True)


@SerializerValidations(serializer=shapes.BlockWorkerSerializer).validate
def _unblock(request: Request, worker_id: int) -> Response:
    return WorkerView().block_extract(request.params, request.scope, request.user, worker_id, False)


@SerializerValidations(serializer=shapes.EntryList).validate
def _history(request: Request, worker_id: int) -> Response:
    return WorkerView().history_extract(request.params, request.scope, request.user, worker_id)


@SerializerValidations(serializer=shapes.PhotoSerializer).validate
def _photo(request: Request, worker_id: int) -> Response:
    return WorkerPhotoView().add_extract(request.params["photo"], request.scope, request.user, worker_id)


class StaffAttendanceController:
    @_list_schema("attendance_staff_list", "StaffAttendance", shapes.AttendanceData, shapes.STAFF_SORT,
                  shapes.STAFF_FILTERS)
    @extend_schema(methods=["POST"], request=shapes.MarkInSerializer, responses=Attendance, tags=TAGS)
    @api_view(["GET", "POST"])
    @permission_classes([CanMarkStaff])
    def collection(request: Request) -> Response:
        return _mark_in(request) if request.method == "POST" else _attendance(request)

    @extend_schema(parameters=[shapes.RosterQuerySerializer], responses=Roster, tags=TAGS)
    @api_view(["GET"])
    @permission_classes([CanMarkStaff])
    def roster(request: Request) -> Response:
        return _roster(request)

    @extend_schema(request=shapes.CheckOutSerializer, responses=Attendance, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([CanMarkStaff])
    def check_out(request: Request, attendance_id: int) -> Response:
        return _mark_out(request, attendance_id=attendance_id)

    @extend_schema(methods=["PATCH"], request=shapes.CorrectAttendanceSerializer, responses=Attendance, tags=TAGS)
    @extend_schema(methods=["DELETE"], responses=Attendance, tags=TAGS)
    @api_view(["PATCH", "DELETE"])
    @permission_classes([by_method(PATCH=CanCorrect, DELETE=CanMarkStaff)])
    def detail(request: Request, attendance_id: int) -> Response:
        if request.method == "PATCH":
            return _correct(request, attendance_id=attendance_id)
        return StaffAttendanceView().cancel_extract(request.scope, request.user, attendance_id)


class WorkerController:
    @_list_schema("attendance_workers_list", "DomesticWorker", shapes.WorkerData, shapes.WORKER_SORT,
                  shapes.WORKER_FILTERS)
    @extend_schema(methods=["POST"], request=shapes.AddWorkerSerializer, responses=Worker, tags=TAGS)
    @api_view(["GET", "POST"])
    @permission_classes([IsMember])
    def collection(request: Request) -> Response:
        return _add_worker(request) if request.method == "POST" else _workers(request)

    @extend_schema(methods=["DELETE"], parameters=[shapes.RemoveWorkerSerializer], responses=Removed, tags=TAGS)
    @extend_schema(methods=["PATCH"], request=shapes.UpdateWorkerSerializer, responses=Worker, tags=TAGS)
    @api_view(["PATCH", "DELETE"])
    @permission_classes([by_method(PATCH=CanCorrect, DELETE=IsMember)])
    def detail(request: Request, worker_id: int) -> Response:
        if request.method == "PATCH":
            return _edit_worker(request, worker_id=worker_id)
        return _remove_worker(request, worker_id=worker_id)

    @extend_schema(request=shapes.BlockWorkerSerializer, responses=Worker, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([IsMember])
    def block(request: Request, worker_id: int) -> Response:
        return _block(request, worker_id=worker_id)

    @extend_schema(request=shapes.BlockWorkerSerializer, responses=Worker, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([IsMember])
    def unblock(request: Request, worker_id: int) -> Response:
        return _unblock(request, worker_id=worker_id)

    @extend_schema(request=None, responses=Entry, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([CanRunGate])
    def check_in(request: Request, worker_id: int) -> Response:
        return WorkerView().check_in_extract(request.scope, request.user, worker_id)

    @extend_schema(request=shapes.CheckOutSerializer, responses=Entry, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([CanMarkStaff])
    def check_out(request: Request, worker_id: int) -> Response:
        return _worker_out(request, worker_id=worker_id)

    @_list_schema("attendance_workers_history", "WorkerEntry", shapes.WorkerEntryData, shapes.ENTRY_SORT, {})
    @api_view(["GET"])
    @permission_classes([IsMember])
    def history(request: Request, worker_id: int) -> Response:
        return _history(request, worker_id=worker_id)


class WorkerPhotoController:
    @extend_schema(
        methods=["POST"], request={"multipart/form-data": shapes.PhotoSerializer}, responses=Saved, tags=TAGS
    )
    @extend_schema(methods=["GET"], responses=Link, tags=TAGS)
    @extend_schema(methods=["DELETE"], responses=Saved, tags=TAGS)
    @api_view(["GET", "POST", "DELETE"])
    @parser_classes([MultiPartParser])
    @permission_classes([by_method(GET=IsMember, POST=IsMember, DELETE=CanCorrect)])
    def photo(request: Request, worker_id: int) -> Response:
        if request.method == "DELETE":
            return WorkerPhotoView().remove_extract(request.scope, request.user, worker_id)
        if request.method == "POST":
            return _photo(request, worker_id=worker_id)
        return WorkerPhotoView().link_extract(request.scope, request.user, worker_id)

    @extend_schema(responses={(200, "application/octet-stream"): OpenApiTypes.BINARY}, tags=TAGS)
    @api_view(["GET"])
    @authentication_classes([])
    @permission_classes([AllowAny])
    def download(request: Request, token: str) -> FileResponse:
        """The signed token is the permission; access is checked again when it is used."""
        return WorkerPhotoView().download_extract(token)
