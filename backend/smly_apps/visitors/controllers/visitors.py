from django.http import FileResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    parser_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.exceptions import APIException
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly.constants import Constants
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.visitors.access import (
    CanSeeVisits,
    IsApprovingResident,
    IsViewingResident,
)
from smly_apps.visitors.serializers.request import visitors as request_of
from smly_apps.visitors.serializers.response import visitors as schema
from smly_apps.visitors.throttles import VisitCodeThrottle
from smly_apps.visitors.views.files import VisitFileView
from smly_apps.visitors.views.invitations import InvitationView
from smly_apps.visitors.views.visits import VisitView

TAGS = ["visitors"]
CanRegister = has_permission(Perm.visitor_register)
CanManage = has_permission(Perm.visitor_manage)

VISIT_SORT = {"createdAt": "created_at", "name": "name"}
VISIT_FILTERS = {
    "societyId": "society_id__exact", "flatId": "flat_id__exact", "gateId": "gate_id__exact",
    "status": "status__iexact",
}
VisitList = get_all_serializer("VisitListSerializer", VISIT_SORT, VISIT_FILTERS)
PASS_SORT = {"createdAt": "created_at", "validUntil": "valid_until"}
PASS_FILTERS = {"flatId": "flat_id__exact"}
PassList = get_all_serializer("VisitInvitationListSerializer", PASS_SORT, PASS_FILTERS)

VisitResponse = envelope("Visit", schema.VisitData())
PassResponse = envelope("VisitInvitation", schema.VisitInvitationData())
LinkResponse = envelope("VisitFileLink", schema.VisitLinkData())


def _list_schema(operation_id: str, name: str = "Visit", item=schema.VisitData, sort=VISIT_SORT,
                 filters=VISIT_FILTERS):
    return extend_schema(
        methods=["GET"], operation_id=operation_id,
        parameters=SwaggerPage.get_all_parameters(tuple(sort), tuple(filters)),
        responses=envelope(f"{name}List", page_of(name, item)), tags=TAGS,
    )


def _write(method: str, request, response, status_code: int = 200):
    return extend_schema(
        methods=[method], request=request,
        responses=SwaggerPage.response(response=response, status_code=status_code), tags=TAGS,
    )


def _upload_schema(name: str, data):
    return extend_schema(
        request={"multipart/form-data": request_of.VisitUploadSerializer},
        responses=SwaggerPage.response(response=envelope(name, data), status_code=201), tags=TAGS,
    )


def _read(response):
    return extend_schema(methods=["GET"], responses=response, tags=TAGS)


@SerializerValidations(serializer=VisitList).validate
def _visits(request: Request) -> Response:
    return VisitView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=VisitList).validate
def _active(request: Request) -> Response:
    return VisitView().active_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=VisitList).validate
def _mine(request: Request) -> Response:
    return VisitView().mine_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=VisitList).validate
def _pending(request: Request) -> Response:
    return VisitView().pending_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.CreateVisitSerializer).validate
def _create(request: Request) -> Response:
    key = request.headers.get("Idempotency-Key", "")
    return VisitView().create_extract(request.params, key, request.scope, request.user)


@SerializerValidations(serializer=request_of.UpdateVisitSerializer).validate
def _update(request: Request, visit_id: int) -> Response:
    return VisitView().update_extract(request.params.changes, request.scope, request.user, visit_id)


@SerializerValidations(serializer=request_of.VisitStatisticsSerializer).validate
def _statistics(request: Request) -> Response:
    return VisitView().statistics_extract(request.params, request.scope)


@SerializerValidations(serializer=request_of.VerifyCodeSerializer).validate
def _verify(request: Request) -> Response:
    return InvitationView().verify_extract(request.params, request.scope)


@SerializerValidations(serializer=request_of.VisitUploadSerializer).validate
def _photo(request: Request, visit_id: int) -> Response:
    return VisitFileView().add_photo_extract(request.params.file, request.scope, request.user, visit_id)


@SerializerValidations(serializer=request_of.VisitUploadSerializer).validate
def _document(request: Request, visit_id: int) -> Response:
    return VisitFileView().add_document_extract(request.params.file, request.scope, request.user, visit_id)


@SerializerValidations(serializer=request_of.HideSerializer).validate
def _hide_photo(request: Request, visit_id: int) -> Response:
    return VisitFileView().hide_photo_extract(request.params, request.scope, request.user, visit_id)


@SerializerValidations(serializer=request_of.HideSerializer).validate
def _hide_document(request: Request, visit_id: int, document_id: int) -> Response:
    return VisitFileView().hide_document_extract(
        request.params, request.scope, request.user, visit_id, document_id
    )


@SerializerValidations(serializer=PassList).validate
def _passes(request: Request) -> Response:
    return InvitationView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.CreateVisitInvitationSerializer).validate
def _create_pass(request: Request) -> Response:
    return InvitationView().create_extract(request.params, request.scope, request.user)


class VisitController:
    @extend_schema(request=None, responses={503: envelope("OcrNotConfigured")}, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([CanRegister])
    def extract_details(request: Request) -> Response:
        """Nothing is read from an upload until a provider is chosen."""
        raise OcrNotConfigured

    @_list_schema("visitors_list")
    @_write("POST", request_of.CreateVisitSerializer, VisitResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanSeeVisits, POST=CanRegister)])
    @throttle_classes([VisitCodeThrottle])
    def collection(request: Request) -> Response:
        return _create(request) if request.method == "POST" else _visits(request)

    @_read(VisitResponse)
    @_write("PATCH", request_of.UpdateVisitSerializer, VisitResponse)
    @api_view(["GET", "PATCH"])
    @permission_classes([by_method(GET=CanSeeVisits, PATCH=CanRegister)])
    def detail(request: Request, visit_id: int) -> Response:
        if request.method == "PATCH":
            return _update(request, visit_id=visit_id)
        return VisitView().get_extract(request.scope, request.user, visit_id)

    @_read(envelope("VisitHistory", schema.VisitHistoryData()))
    @api_view(["GET"])
    @permission_classes([CanSeeVisits])
    def history(request: Request, visit_id: int) -> Response:
        return VisitView().history_extract(request.scope, request.user, visit_id)

    @_list_schema("visitors_active_list", "ActiveVisit")
    @api_view(["GET"])
    @permission_classes([CanSeeVisits])
    def active(request: Request) -> Response:
        return _active(request)

    @_list_schema("visitors_mine_list", "MyVisit")
    @api_view(["GET"])
    @permission_classes([IsViewingResident])
    def mine(request: Request) -> Response:
        return _mine(request)

    @_list_schema("visitors_pending_list", "PendingVisit")
    @api_view(["GET"])
    @permission_classes([IsApprovingResident])
    def pending(request: Request) -> Response:
        return _pending(request)

    @_write("POST", None, VisitResponse)
    @api_view(["POST"])
    @permission_classes([IsApprovingResident])
    def approve(request: Request, visit_id: int) -> Response:
        return VisitView().decide_extract(request.scope, request.user, visit_id, True)

    @_write("POST", None, VisitResponse)
    @api_view(["POST"])
    @permission_classes([IsApprovingResident])
    def reject(request: Request, visit_id: int) -> Response:
        return VisitView().decide_extract(request.scope, request.user, visit_id, False)

    @_write("POST", None, VisitResponse)
    @api_view(["POST"])
    @permission_classes([CanRegister])
    def check_in(request: Request, visit_id: int) -> Response:
        return VisitView().move_extract(request.scope, request.user, visit_id, True)

    @_write("POST", None, VisitResponse)
    @api_view(["POST"])
    @permission_classes([CanRegister])
    def check_out(request: Request, visit_id: int) -> Response:
        return VisitView().move_extract(request.scope, request.user, visit_id, False)

    @extend_schema(
        operation_id="visitors_statistics", parameters=[request_of.VisitStatisticsSerializer],
        responses=envelope("VisitStatistics", schema.VisitStatisticsData()), tags=TAGS,
    )
    @api_view(["GET"])
    @permission_classes([CanManage])
    def statistics(request: Request) -> Response:
        return _statistics(request)


class OcrNotConfigured(APIException):
    status_code = 503
    default_detail = Constants.ocr_not_configured


class VisitFileController:
    @_write("POST", request_of.HideSerializer, envelope("VisitPhotoHidden"))
    @api_view(["POST"])
    @permission_classes([CanManage])
    def hide_photo(request: Request, visit_id: int) -> Response:
        return _hide_photo(request, visit_id=visit_id)

    @_write("POST", request_of.HideSerializer, envelope("VisitDocumentHidden"))
    @api_view(["POST"])
    @permission_classes([CanManage])
    def hide_document(request: Request, visit_id: int, document_id: int) -> Response:
        return _hide_document(request, visit_id=visit_id, document_id=document_id)

    @_upload_schema("VisitPhoto", None)
    @api_view(["POST"])
    @parser_classes([MultiPartParser])
    @permission_classes([CanRegister])
    def upload_photo(request: Request, visit_id: int) -> Response:
        return _photo(request, visit_id=visit_id)

    @_upload_schema("VisitDocumentSaved", schema.VisitDocumentData())
    @api_view(["POST"])
    @parser_classes([MultiPartParser])
    @permission_classes([CanRegister])
    def upload_document(request: Request, visit_id: int) -> Response:
        return _document(request, visit_id=visit_id)

    @_read(LinkResponse)
    @api_view(["GET"])
    @permission_classes([CanSeeVisits])
    def photo(request: Request, visit_id: int) -> Response:
        return VisitFileView().photo_link_extract(request.scope, request.user, visit_id)

    @_read(LinkResponse)
    @api_view(["GET"])
    @permission_classes([CanManage])
    def document(request: Request, visit_id: int, document_id: int) -> Response:
        return VisitFileView().document_link_extract(request.scope, request.user, visit_id, document_id)

    @extend_schema(responses={(200, "application/octet-stream"): OpenApiTypes.BINARY}, tags=TAGS)
    @api_view(["GET"])
    @authentication_classes([])
    @permission_classes([AllowAny])
    def download(request: Request, token: str) -> FileResponse:
        """The signed token is the permission; access is checked again when it is used."""
        return VisitFileView().download_extract(token)


class VisitInvitationController:
    @_list_schema("visitors_invitations_list", "VisitInvitation", schema.VisitInvitationData, PASS_SORT,
                  PASS_FILTERS)
    @_write("POST", request_of.CreateVisitInvitationSerializer, PassResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([IsApprovingResident])
    def collection(request: Request) -> Response:
        return _create_pass(request) if request.method == "POST" else _passes(request)

    @_read(PassResponse)
    @api_view(["GET"])
    @permission_classes([IsApprovingResident])
    def detail(request: Request, invitation_id: int) -> Response:
        return InvitationView().get_extract(request.scope, request.user, invitation_id)

    @_write("POST", None, PassResponse)
    @api_view(["POST"])
    @permission_classes([IsApprovingResident])
    def revoke(request: Request, invitation_id: int) -> Response:
        return InvitationView().revoke_extract(request.scope, request.user, invitation_id)

    @_write("POST", request_of.VerifyCodeSerializer, PassResponse)
    @api_view(["POST"])
    @permission_classes([CanRegister])
    @throttle_classes([VisitCodeThrottle])
    def verify(request: Request) -> Response:
        return _verify(request)
