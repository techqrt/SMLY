from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.documents.access import CanRead
from smly_apps.documents.serializers.request import documents as request_of
from smly_apps.documents.serializers.response import schema
from smly_apps.documents.views.categories import CategoryView
from smly_apps.documents.views.documents import DocumentView

TAGS = ["documents"]
CanManage = has_permission(Perm.document_manage)

CATEGORY_SORT = {"name": "name"}
CATEGORY_FILTERS = {"societyId": "society_id__exact", "isActive": "is_active__exact"}
CategoryList = get_all_serializer("DocumentCategoryListSerializer", CATEGORY_SORT, CATEGORY_FILTERS)
SORT = {"createdAt": "created_at", "title": "title"}
FILTERS = {"societyId": "society_id__exact", "categoryId": "category_id__exact"}
DocumentList = get_all_serializer("DocumentListSerializer", SORT, FILTERS)

CategoryResponse = envelope("DocumentCategory", schema.DocumentCategoryData())
CategoryListResponse = envelope("DocumentCategoryList", page_of("DocumentCategory", schema.DocumentCategoryData))
CategoryMessage = envelope("DocumentCategoryMessage")
DocumentResponse = envelope("Document", schema.DocumentData())
DocumentListResponse = envelope("DocumentList", page_of("Document", schema.DocumentData))
LinkResponse = envelope("DocumentLink")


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
    return CategoryView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.CreateDocumentCategorySerializer).validate
def _create_category(request: Request) -> Response:
    return CategoryView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.UpdateDocumentCategorySerializer).validate
def _update_category(request: Request, category_id: int) -> Response:
    return CategoryView().update_extract(request.params.changes, request.scope, request.user, category_id)


def _listing(mine: bool):
    @SerializerValidations(serializer=DocumentList).validate
    def get(request: Request) -> Response:
        return DocumentView().get_all_extract(request.params, request.scope, request.user, mine)

    return get


_all, _mine = _listing(False), _listing(True)


@SerializerValidations(serializer=request_of.UploadDocumentSerializer).validate
def _upload(request: Request) -> Response:
    key = request.headers.get("Idempotency-Key", "")
    return DocumentView().create_extract(request.params, key, request.scope, request.user)


@SerializerValidations(serializer=request_of.UpdateDocumentSerializer).validate
def _update(request: Request, document_id: int) -> Response:
    return DocumentView().update_extract(request.params.changes, request.scope, request.user, document_id)


class CategoryController:
    @_list_schema("document_categories_list", CATEGORY_SORT, CATEGORY_FILTERS, CategoryListResponse)
    @_write(request_of.CreateDocumentCategorySerializer, CategoryResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanRead, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create_category(request) if request.method == "POST" else _categories(request)

    @_write(request_of.UpdateDocumentCategorySerializer, CategoryResponse, method="PATCH")
    @extend_schema(methods=["DELETE"], responses=CategoryMessage, tags=TAGS)
    @api_view(["PATCH", "DELETE"])
    @permission_classes([CanManage])
    def detail(request: Request, category_id: int) -> Response:
        if request.method == "PATCH":
            return _update_category(request, category_id=category_id)
        view = CategoryView()
        return view.update_extract(
            {"is_active": False}, request.scope, request.user, category_id, view.data_delete
        )


class DocumentController:
    @_list_schema("documents_list", SORT, FILTERS, DocumentListResponse)
    @extend_schema(
        methods=["POST"], request={"multipart/form-data": request_of.UploadDocumentSerializer},
        parameters=[OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER, required=False)],
        responses=SwaggerPage.response(response=DocumentResponse, status_code=201), tags=TAGS,
    )
    @api_view(["GET", "POST"])
    @parser_classes([MultiPartParser])
    @permission_classes([by_method(GET=CanRead, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _upload(request) if request.method == "POST" else _all(request)

    @_list_schema("documents_my_documents", SORT, FILTERS, DocumentListResponse)
    @api_view(["GET"])
    @permission_classes([CanRead])
    def mine(request: Request) -> Response:
        return _mine(request)

    @extend_schema(methods=["GET"], responses=DocumentResponse, tags=TAGS)
    @_write(request_of.UpdateDocumentSerializer, DocumentResponse, method="PATCH")
    @extend_schema(methods=["DELETE"], responses=DocumentResponse, tags=TAGS)
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([by_method(GET=CanRead, PATCH=CanManage, DELETE=CanManage)])
    def detail(request: Request, document_id: int) -> Response:
        if request.method == "PATCH":
            return _update(request, document_id=document_id)
        if request.method == "DELETE":
            return DocumentView().archive_extract(request.scope, request.user, document_id)
        return DocumentView().get_extract(request.scope, request.user, document_id)

    @extend_schema(methods=["POST"], request=None, responses=DocumentResponse, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def restore(request: Request, document_id: int) -> Response:
        return DocumentView().restore_extract(request.scope, request.user, document_id)

    @extend_schema(methods=["GET"], responses=LinkResponse, tags=TAGS)
    @api_view(["GET"])
    @permission_classes([CanRead])
    def link(request: Request, document_id: int) -> Response:
        return DocumentView().link_extract(request.scope, request.user, document_id)

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY}, tags=TAGS)
    @api_view(["GET"])
    @permission_classes([AllowAny])
    def download(request: Request, token: str):
        return DocumentView().download_extract(token)
