from django.http import FileResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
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
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.security.serializers.request import security as request_of
from smly_apps.security.serializers.response import security as schema
from smly_apps.security.views.gates import GateView
from smly_apps.security.views.guards import GuardView
from smly_apps.security.views.handover import HandoverView
from smly_apps.security.views.incidents import IncidentView
from smly_apps.security.views.overview import OverviewView
from smly_apps.security.views.shifts import ShiftView
from smly_apps.staff.serializers.response.schema import StaffData

TAGS = ["security"]
CanView = has_permission(Perm.security_view)
CanManage = has_permission(Perm.security_manage)
CanDuty = has_permission(Perm.security_duty)
CanViewGuards = has_permission(Perm.staff_view)
CanManageGuards = has_permission(Perm.staff_manage)


def _list(name: str, sort: dict, filters: dict) -> tuple:
    filters = {"societyId": "society_id__exact", **filters}
    return get_all_serializer(name, sort, filters), sort, filters


GuardList = _list("GuardListSerializer", {"name": "name", "joinedOn": "joined_on"}, {"hasLeft": "left_on__isnull"})
GateList = _list("GateListSerializer", {"name": "name"}, {"isActive": "is_active__exact"})
ShiftList = _list("ShiftListSerializer", {"startsAt": "starts_at"},
                  {"guardId": "staff_id__exact", "gateId": "gate_id__exact"})
IncidentList = _list("IncidentListSerializer", {"occurredAt": "occurred_at"},
                     {"status": "status__iexact", "kind": "kind__iexact", "gateId": "gate_id__exact"})
ActivityList = _list("ActivityListSerializer", {"createdAt": "created_at"},
                     {"userId": "actor_id__exact", "action": "action__iexact"})
HandoverList = _list("HandoverListSerializer", {"createdAt": "created_at"}, {})

GuardResponse = envelope("Guard", StaffData())
GateResponse = envelope("Gate", schema.GateData())
ShiftResponse = envelope("Shift", schema.ShiftData())
ShiftsResponse = envelope("Shifts", type("ShiftsData", (serializers.Serializer,), {
    "shifts": schema.ShiftData(many=True)})())
IncidentResponse = envelope("Incident", schema.IncidentData())
HandoverResponse = envelope("Handover", schema.HandoverData())
LinkResponse = envelope("SecurityFileLink", schema.SignedLinkData())


def _list_schema(operation_id: str, listing: tuple, name: str, item: type):
    return extend_schema(
        methods=["GET"], operation_id=operation_id,
        parameters=SwaggerPage.get_all_parameters(tuple(listing[1]), tuple(listing[2])),
        responses=envelope(f"{name}List", page_of(name, item)), tags=TAGS,
    )


def _write(method: str, request, response, status_code: int = 200, parameters: list | None = None):
    return extend_schema(
        methods=[method], request=request, parameters=parameters,
        responses=SwaggerPage.response(response=response, status_code=status_code), tags=TAGS,
    )


def _read(response):
    return extend_schema(methods=["GET"], responses=response, tags=TAGS)


@SerializerValidations(serializer=GuardList[0]).validate
def _guards(request: Request) -> Response:
    return GuardView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=request_of.CreateGuardSerializer).validate
def _create_guard(request: Request) -> Response:
    return GuardView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.UpdateGuardSerializer).validate
def _update_guard(request: Request, guard_id: int) -> Response:
    return GuardView().update_extract(request.params.changes, request.scope, request.user, guard_id)


@SerializerValidations(serializer=GateList[0]).validate
def _gates(request: Request) -> Response:
    return GateView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=request_of.CreateGateSerializer).validate
def _create_gate(request: Request) -> Response:
    return GateView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.UpdateGateSerializer).validate
def _update_gate(request: Request, gate_id: int) -> Response:
    return GateView().update_extract(request.params.changes, request.scope, request.user, gate_id)


@SerializerValidations(serializer=ShiftList[0]).validate
def _shifts(request: Request) -> Response:
    return ShiftView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=ShiftList[0]).validate
def _attendance(request: Request) -> Response:
    return ShiftView().get_all_extract(request.params, request.scope, request.user, attendance=True)


@SerializerValidations(serializer=request_of.CreateShiftSerializer).validate
def _create_shift(request: Request) -> Response:
    return ShiftView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.UpdateShiftSerializer).validate
def _update_shift(request: Request, shift_id: int) -> Response:
    return ShiftView().update_extract(request.params.changes, request.scope, request.user, shift_id)


@SerializerValidations(serializer=request_of.CheckInSerializer).validate
def _check_in(request: Request, shift_id: int) -> Response:
    return ShiftView().check_in_extract(request.params.photo, request.scope, request.user, shift_id)


@SerializerValidations(serializer=IncidentList[0]).validate
def _incidents(request: Request) -> Response:
    return IncidentView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=request_of.CreateIncidentSerializer).validate
def _create_incident(request: Request) -> Response:
    key = request.headers.get("Idempotency-Key", "")
    return IncidentView().create_extract(request.params, key, request.scope, request.user)


@SerializerValidations(serializer=request_of.UpdateIncidentSerializer).validate
def _update_incident(request: Request, incident_id: int) -> Response:
    return IncidentView().update_extract(request.params.changes, request.scope, request.user, incident_id)


@SerializerValidations(serializer=request_of.ResolveSerializer).validate
def _resolve(request: Request, incident_id: int) -> Response:
    return IncidentView().resolve_extract(request.params, request.scope, request.user, incident_id)


@SerializerValidations(serializer=request_of.IncidentPhotoSerializer).validate
def _add_photo(request: Request, incident_id: int) -> Response:
    return IncidentView().add_photo_extract(request.params.file, request.scope, request.user, incident_id)


@SerializerValidations(serializer=request_of.HidePhotoSerializer).validate
def _hide_photo(request: Request, incident_id: int, photo_id: int) -> Response:
    return IncidentView().hide_photo_extract(request.params, request.scope, request.user, incident_id, photo_id)


@SerializerValidations(serializer=ActivityList[0]).validate
def _activity(request: Request) -> Response:
    return OverviewView().activity_extract(request.params, request.scope)


@SerializerValidations(serializer=HandoverList[0]).validate
def _handovers(request: Request) -> Response:
    return HandoverView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=request_of.CreateHandoverSerializer).validate
def _create_handover(request: Request) -> Response:
    return HandoverView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.SecurityDashboardSerializer).validate
def _dashboard(request: Request) -> Response:
    return OverviewView().dashboard_extract(request.params, request.scope, request.user)


class GuardController:
    @_list_schema("security_guards_list", GuardList, "Guard", StaffData)
    @_write("POST", request_of.CreateGuardSerializer, GuardResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanViewGuards, POST=CanManageGuards)])
    def collection(request: Request) -> Response:
        return _create_guard(request) if request.method == "POST" else _guards(request)

    @_read(GuardResponse)
    @_write("PATCH", request_of.UpdateGuardSerializer, GuardResponse)
    @extend_schema(methods=["DELETE"], responses=envelope("GuardMessage"), tags=TAGS)
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([by_method(GET=CanViewGuards, PATCH=CanManageGuards, DELETE=CanManageGuards)])
    def detail(request: Request, guard_id: int) -> Response:
        if request.method == "PATCH":
            return _update_guard(request, guard_id=guard_id)
        if request.method == "DELETE":
            return GuardView().delete_extract(request.scope, request.user, guard_id)
        return GuardView().get_extract(request.scope, guard_id)


class GateController:
    @_list_schema("security_gates_list", GateList, "Gate", schema.GateData)
    @_write("POST", request_of.CreateGateSerializer, GateResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanView, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create_gate(request) if request.method == "POST" else _gates(request)

    @_write("PATCH", request_of.UpdateGateSerializer, GateResponse)
    @extend_schema(methods=["DELETE"], responses=GateResponse, tags=TAGS)
    @api_view(["PATCH", "DELETE"])
    @permission_classes([CanManage])
    def detail(request: Request, gate_id: int) -> Response:
        if request.method == "DELETE":
            return GateView().update_extract({"is_active": False}, request.scope, request.user, gate_id)
        return _update_gate(request, gate_id=gate_id)


class ShiftController:
    @_list_schema("security_shifts_list", ShiftList, "Shift", schema.ShiftData)
    @_write("POST", request_of.CreateShiftSerializer, ShiftsResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanView, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create_shift(request) if request.method == "POST" else _shifts(request)

    @_read(ShiftResponse)
    @_write("PATCH", request_of.UpdateShiftSerializer, ShiftResponse)
    @api_view(["GET", "PATCH"])
    @permission_classes([by_method(GET=CanView, PATCH=CanManage)])
    def detail(request: Request, shift_id: int) -> Response:
        if request.method == "PATCH":
            return _update_shift(request, shift_id=shift_id)
        return ShiftView().get_extract(request.scope, request.user, shift_id)

    @_list_schema("security_attendance_list", ShiftList, "Attendance", schema.ShiftData)
    @api_view(["GET"])
    @permission_classes([CanView])
    def attendance(request: Request) -> Response:
        return _attendance(request)

    @extend_schema(
        request={"multipart/form-data": request_of.CheckInSerializer}, responses=ShiftResponse, tags=TAGS
    )
    @api_view(["POST"])
    @parser_classes([MultiPartParser])
    @permission_classes([CanDuty])
    def check_in(request: Request, shift_id: int) -> Response:
        return _check_in(request, shift_id=shift_id)

    @_write("POST", None, ShiftResponse)
    @api_view(["POST"])
    @permission_classes([CanDuty])
    def check_out(request: Request, shift_id: int) -> Response:
        return ShiftView().check_out_extract(request.scope, request.user, shift_id)

    @_read(LinkResponse)
    @api_view(["GET"])
    @permission_classes([CanView])
    def photo(request: Request, shift_id: int) -> Response:
        return ShiftView().photo_extract(request.scope, request.user, shift_id)


class IncidentController:
    @_list_schema("security_incidents_list", IncidentList, "Incident", schema.IncidentData)
    @_write(
        "POST", request_of.CreateIncidentSerializer, IncidentResponse, 201,
        parameters=[OpenApiParameter("Idempotency-Key", OpenApiTypes.STR, OpenApiParameter.HEADER)],
    )
    @api_view(["GET", "POST"])
    @permission_classes([CanView])
    def collection(request: Request) -> Response:
        return _create_incident(request) if request.method == "POST" else _incidents(request)

    @_read(IncidentResponse)
    @_write("PATCH", request_of.UpdateIncidentSerializer, IncidentResponse)
    @api_view(["GET", "PATCH"])
    @permission_classes([by_method(GET=CanView, PATCH=CanManage)])
    def detail(request: Request, incident_id: int) -> Response:
        if request.method == "PATCH":
            return _update_incident(request, incident_id=incident_id)
        return IncidentView().get_extract(request.scope, incident_id)

    @_write("POST", request_of.ResolveSerializer, IncidentResponse)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def resolve(request: Request, incident_id: int) -> Response:
        return _resolve(request, incident_id=incident_id)

    @extend_schema(
        request={"multipart/form-data": request_of.IncidentPhotoSerializer},
        responses=SwaggerPage.response(
            response=envelope("IncidentPhoto", schema.PhotoData()), status_code=201
        ),
        tags=TAGS,
    )
    @api_view(["POST"])
    @parser_classes([MultiPartParser])
    @permission_classes([CanView])
    def add_photo(request: Request, incident_id: int) -> Response:
        return _add_photo(request, incident_id=incident_id)

    @_read(LinkResponse)
    @api_view(["GET"])
    @permission_classes([CanView])
    def photo(request: Request, incident_id: int, photo_id: int) -> Response:
        return IncidentView().photo_link_extract(request.scope, request.user, incident_id, photo_id)


    @_write("POST", request_of.HidePhotoSerializer, IncidentResponse)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def hide_photo(request: Request, incident_id: int, photo_id: int) -> Response:
        return _hide_photo(request, incident_id=incident_id, photo_id=photo_id)


class HandoverController:
    @_list_schema("security_handovers_list", HandoverList, "Handover", schema.HandoverData)
    @_write("POST", request_of.CreateHandoverSerializer, HandoverResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanView, POST=CanDuty)])
    def collection(request: Request) -> Response:
        return _create_handover(request) if request.method == "POST" else _handovers(request)

    @_write("POST", None, HandoverResponse)
    @api_view(["POST"])
    @permission_classes([CanDuty])
    def acknowledge(request: Request, handover_id: int) -> Response:
        return HandoverView().acknowledge_extract(request.scope, request.user, handover_id)


class OverviewController:
    @_list_schema("security_activity_list", ActivityList, "Activity", schema.ActivityData)
    @api_view(["GET"])
    @permission_classes([CanManage])
    def activity(request: Request) -> Response:
        return _activity(request)

    @extend_schema(
        operation_id="security_dashboard", parameters=[request_of.SecurityDashboardSerializer],
        responses=envelope("SecurityDashboard", schema.SecurityDashboardData()), tags=TAGS,
    )
    @api_view(["GET"])
    @permission_classes([CanView])
    def dashboard(request: Request) -> Response:
        return _dashboard(request)

    @extend_schema(responses={(200, "application/octet-stream"): OpenApiTypes.BINARY}, tags=TAGS)
    @api_view(["GET"])
    @authentication_classes([])
    @permission_classes([AllowAny])
    def download(request: Request, token: str) -> FileResponse:
        """The signed token is the permission; access is checked again when it is used."""
        return OverviewView().download_extract(token)
