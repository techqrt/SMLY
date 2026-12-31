from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

from smly.constants import Roles
from smly_apps.access.permission_registry import Perm
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import IsMember, by_method, has_permission, has_role
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.complaints.serializers.request import complaints as request_of
from smly_apps.complaints.serializers.response import schema
from smly_apps.complaints.views.categories import CategoryView
from smly_apps.complaints.views.complaints import ComplaintView
from smly_apps.complaints.views.files import ComplaintFileView

TAGS = ["complaints"]
CanManage = has_permission(Perm.complaint_manage)
IsWorker = has_role(Roles.staff, Roles.guard, Roles.service_provider)

CATEGORY_SORT = {"name": "name"}
CATEGORY_FILTERS = {"societyId": "society_id__exact", "isActive": "is_active__exact"}
CategoryList = get_all_serializer("ComplaintCategoryListSerializer", CATEGORY_SORT, CATEGORY_FILTERS)
SORT = {"createdAt": "created_at", "number": "number", "priority": "priority_rank"}
FILTERS = {
    "societyId": "society_id__exact", "flatId": "flat_id__exact", "categoryId": "category_id__exact",
    "status": "status__iexact", "priority": "priority__iexact",
}
ComplaintList = get_all_serializer("ComplaintListSerializer", SORT, FILTERS)
EventList = get_all_serializer("ComplaintEventListSerializer")

CategoryResponse = envelope("ComplaintCategory", schema.ComplaintCategoryData())
ComplaintResponse = envelope("Complaint", schema.ComplaintData())
CategoryListResponse = envelope(
    "ComplaintCategoryList", page_of("ComplaintCategory", schema.ComplaintCategoryData)
)
ComplaintListResponse = envelope("ComplaintList", page_of("Complaint", schema.ComplaintData))


def _list_schema(operation_id: str, sort: dict, filters: dict, response):
    return extend_schema(
        methods=["GET"], operation_id=operation_id,
        parameters=SwaggerPage.get_all_parameters(tuple(sort), tuple(filters)), responses=response, tags=TAGS,
    )


def _write(request, response, status_code: int = 200, method: str = "POST"):
    return extend_schema(
        methods=[method], request=request,
        responses=SwaggerPage.response(response=response, status_code=status_code), tags=TAGS,
    )


@SerializerValidations(serializer=CategoryList).validate
def _categories(request: Request) -> Response:
    return CategoryView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=request_of.CreateComplaintCategorySerializer).validate
def _create_category(request: Request) -> Response:
    return CategoryView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.UpdateComplaintCategorySerializer).validate
def _update_category(request: Request, category_id: int) -> Response:
    return CategoryView().update_extract(request.params.changes, request.scope, request.user, category_id)


def _listing(only):
    @SerializerValidations(serializer=ComplaintList).validate
    def get(request: Request) -> Response:
        return ComplaintView().get_all_extract(request.params, request.scope, request.user, only)

    return get


_all, _raised_list, _assigned_list = _listing(None), _listing("raised"), _listing("assigned")


@SerializerValidations(serializer=request_of.CreateComplaintSerializer).validate
def _create(request: Request) -> Response:
    key = request.headers.get("Idempotency-Key", "")
    return ComplaintView().create_extract(request.params, key, request.scope, request.user)


@SerializerValidations(serializer=request_of.UpdateComplaintSerializer).validate
def _update(request: Request, complaint_id: int) -> Response:
    return ComplaintView().update_extract(request.params.changes, request.scope, request.user, complaint_id)


@SerializerValidations(serializer=EventList).validate
def _history(request: Request, complaint_id: int) -> Response:
    return ComplaintView().history_extract(request.params, request.scope, request.user, complaint_id)


@SerializerValidations(serializer=request_of.ComplaintFileSerializer).validate
def _upload(request: Request, complaint_id: int) -> Response:
    return ComplaintFileView().add_extract(request.params.file, request.scope, request.user, complaint_id)


def _action(serializer: type, name: str, permission: type):
    """One POST that validates its body and calls `ComplaintView.<name>_extract`."""

    @SerializerValidations(serializer=serializer).validate
    def call(request: Request, complaint_id: int) -> Response:
        method = getattr(ComplaintView(), f"{name}_extract")
        return method(request.params, request.scope, request.user, complaint_id)

    @api_view(["POST"])
    @permission_classes([permission])
    def view(request: Request, complaint_id: int) -> Response:
        return call(request, complaint_id=complaint_id)

    return _write(serializer, ComplaintResponse)(view)


class CategoryController:
    @_list_schema("complaint_categories_list", CATEGORY_SORT, CATEGORY_FILTERS, CategoryListResponse)
    @_write(request_of.CreateComplaintCategorySerializer, CategoryResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=IsMember, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create_category(request) if request.method == "POST" else _categories(request)

    @_write(request_of.UpdateComplaintCategorySerializer, CategoryResponse, method="PATCH")
    @extend_schema(methods=["DELETE"], responses=envelope("ComplaintCategoryMessage"), tags=TAGS)
    @api_view(["PATCH", "DELETE"])
    @permission_classes([CanManage])
    def detail(request: Request, category_id: int) -> Response:
        if request.method == "PATCH":
            return _update_category(request, category_id=category_id)
        view = CategoryView()
        return view.update_extract(
            {"is_active": False}, request.scope, request.user, category_id, view.data_delete
        )


class ComplaintController:
    @_list_schema("complaints_list", SORT, FILTERS, ComplaintListResponse)
    @_write(request_of.CreateComplaintSerializer, ComplaintResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([IsMember])
    def collection(request: Request) -> Response:
        return _create(request) if request.method == "POST" else _all(request)

    @_list_schema("complaints_my_complaints", SORT, FILTERS, ComplaintListResponse)
    @api_view(["GET"])
    @permission_classes([IsMember])
    def mine(request: Request) -> Response:
        return _raised_list(request)

    @_list_schema("complaints_my_assignments", SORT, FILTERS, ComplaintListResponse)
    @api_view(["GET"])
    @permission_classes([IsWorker])
    def my_assignments(request: Request) -> Response:
        return _assigned_list(request)

    @extend_schema(methods=["GET"], responses=ComplaintResponse, tags=TAGS)
    @_write(request_of.UpdateComplaintSerializer, ComplaintResponse, method="PATCH")
    @extend_schema(methods=["DELETE"], responses=ComplaintResponse, tags=TAGS)
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([IsMember])
    def detail(request: Request, complaint_id: int) -> Response:
        if request.method == "PATCH":
            return _update(request, complaint_id=complaint_id)
        if request.method == "DELETE":
            return ComplaintView().cancel_extract(request.scope, request.user, complaint_id)
        return ComplaintView().get_extract(request.scope, request.user, complaint_id)

    @_list_schema(
        "complaints_history", {}, {},
        envelope("ComplaintEventList", page_of("ComplaintEvent", schema.ComplaintEventData)),
    )
    @api_view(["GET"])
    @permission_classes([IsMember])
    def history(request: Request, complaint_id: int) -> Response:
        return _history(request, complaint_id=complaint_id)

    assign = _action(request_of.AssignComplaintSerializer, "assign", CanManage)
    reject = _action(request_of.ComplaintReasonSerializer, "reject", CanManage)
    confirm = _action(request_of.ComplaintNoteSerializer, "confirm", CanManage)
    send_back = _action(request_of.ComplaintReasonSerializer, "send_back", CanManage)
    start = _action(request_of.ComplaintNoteSerializer, "start", IsMember)
    complete = _action(request_of.ComplaintNoteSerializer, "complete", IsMember)
    reopen = _action(request_of.ComplaintNoteSerializer, "reopen", IsMember)
    feedback = _action(request_of.ComplaintFeedbackSerializer, "feedback", IsMember)
    hide = _action(request_of.ComplaintReasonSerializer, "hide", CanManage)
    unhide = _action(request_of.ComplaintNoteSerializer, "unhide", CanManage)


class FileController:
    @extend_schema(
        request={"multipart/form-data": request_of.ComplaintFileSerializer},
        responses=SwaggerPage.response(response=envelope("ComplaintFile"), status_code=201), tags=TAGS,
    )
    @api_view(["POST"])
    @parser_classes([MultiPartParser])
    @permission_classes([IsMember])
    def upload(request: Request, complaint_id: int) -> Response:
        return _upload(request, complaint_id=complaint_id)

    @extend_schema(methods=["GET"], responses=envelope("ComplaintFileLink"), tags=TAGS)
    @extend_schema(methods=["DELETE"], responses=envelope("ComplaintFileMessage"), tags=TAGS)
    @api_view(["GET", "DELETE"])
    @permission_classes([IsMember])
    def link(request: Request, complaint_id: int, file_id: int) -> Response:
        if request.method == "DELETE":
            return ComplaintFileView().remove_extract(request.scope, request.user, complaint_id, file_id)
        return ComplaintFileView().link_extract(request.scope, request.user, complaint_id, file_id)

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY}, tags=TAGS)
    @api_view(["GET"])
    @permission_classes([AllowAny])
    def download(request: Request, token: str):
        return ComplaintFileView().download_extract(token)
