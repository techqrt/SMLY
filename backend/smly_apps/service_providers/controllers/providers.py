from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import IsMember, by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.service_providers.serializers.request import providers as request_of
from smly_apps.service_providers.serializers.response import schema
from smly_apps.service_providers.views.categories import CategoryView
from smly_apps.service_providers.views.providers import CATEGORY_FILTER, ProviderView
from smly_apps.service_providers.views.services import ServiceView

TAGS = ["service-providers"]
CanManage = has_permission(Perm.provider_manage)


def _list(name: str, sort: dict, filters: dict) -> tuple:
    return get_all_serializer(name, sort, filters), sort, filters


CategoryList = _list(
    "ServiceCategoryListSerializer", {"name": "name"},
    {"societyId": "society_id__exact", "isActive": "is_active__exact"},
)
ProviderList = _list(
    "ProviderListSerializer", {"businessName": "business_name", "createdAt": "created_at"},
    {"societyId": "society_id__exact", "isActive": "is_active__exact", "categoryId": CATEGORY_FILTER},
)
ServiceList = _list("ProviderServiceListSerializer", {"name": "name"}, {"isActive": "is_active__exact"})

CategoryResponse = envelope("ServiceCategory", schema.ServiceCategoryData())
ProviderResponse = envelope("Provider", schema.ProviderData())
ServiceResponse = envelope("ProviderService", schema.ProviderServiceData())


def _list_schema(operation_id: str, listing: tuple, name: str, item: type):
    return extend_schema(
        methods=["GET"], operation_id=operation_id,
        parameters=SwaggerPage.get_all_parameters(tuple(listing[1]), tuple(listing[2])),
        responses=envelope(f"{name}List", page_of(name, item)), tags=TAGS,
    )


def _create_schema(serializer: type, response):
    return extend_schema(
        methods=["POST"], request=serializer,
        responses=SwaggerPage.response(response=response, status_code=201), tags=TAGS,
    )


def _detail_schema(serializer: type, response, name: str, read: bool = True):
    def apply(func):
        if read:
            func = extend_schema(methods=["GET"], responses=response, tags=TAGS)(func)
        func = extend_schema(methods=["PATCH"], request=serializer, responses=response, tags=TAGS)(func)
        return extend_schema(methods=["DELETE"], responses=envelope(name), tags=TAGS)(func)

    return apply


@SerializerValidations(serializer=CategoryList[0]).validate
def _categories(request: Request) -> Response:
    return CategoryView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=request_of.CreateServiceCategorySerializer).validate
def _create_category(request: Request) -> Response:
    return CategoryView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.UpdateServiceCategorySerializer).validate
def _update_category(request: Request, category_id: int) -> Response:
    return CategoryView().update_extract(request.params.changes, request.scope, request.user, category_id)


@SerializerValidations(serializer=ProviderList[0]).validate
def _providers(request: Request) -> Response:
    return ProviderView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.CreateProviderSerializer).validate
def _create_provider(request: Request) -> Response:
    return ProviderView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.UpdateProviderSerializer).validate
def _update_provider(request: Request, provider_id: int) -> Response:
    return ProviderView().update_extract(request.params.changes, request.scope, request.user, provider_id)


@SerializerValidations(serializer=ServiceList[0]).validate
def _services(request: Request, provider_id: int) -> Response:
    return ServiceView().get_all_extract(request.params, request.scope, request.user, provider_id)


@SerializerValidations(serializer=request_of.CreateServiceSerializer).validate
def _create_service(request: Request, provider_id: int) -> Response:
    return ServiceView().create_extract(request.params, request.scope, request.user, provider_id)


@SerializerValidations(serializer=request_of.UpdateServiceSerializer).validate
def _update_service(request: Request, service_id: int) -> Response:
    return ServiceView().update_extract(request.params.changes, request.scope, request.user, service_id)


class CategoryController:
    @_list_schema("service_categories_list", CategoryList, "ServiceCategory", schema.ServiceCategoryData)
    @_create_schema(request_of.CreateServiceCategorySerializer, CategoryResponse)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=IsMember, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create_category(request) if request.method == "POST" else _categories(request)

    @_detail_schema(request_of.UpdateServiceCategorySerializer, CategoryResponse, "ServiceCategoryMessage")
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([by_method(GET=IsMember, PATCH=CanManage, DELETE=CanManage)])
    def detail(request: Request, category_id: int) -> Response:
        if request.method == "PATCH":
            return _update_category(request, category_id=category_id)
        view = CategoryView()
        if request.method == "DELETE":
            return view.update_extract(
                {"is_active": False}, request.scope, request.user, category_id, view.data_delete
            )
        return view.get_extract(request.scope, category_id)


class ProviderController:
    @_list_schema("service_providers_list", ProviderList, "Provider", schema.ProviderData)
    @_create_schema(request_of.CreateProviderSerializer, ProviderResponse)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=IsMember, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create_provider(request) if request.method == "POST" else _providers(request)

    @_detail_schema(request_of.UpdateProviderSerializer, ProviderResponse, "ProviderMessage")
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([by_method(GET=IsMember, PATCH=CanManage, DELETE=CanManage)])
    def detail(request: Request, provider_id: int) -> Response:
        if request.method == "PATCH":
            return _update_provider(request, provider_id=provider_id)
        view = ProviderView()
        if request.method == "DELETE":
            return view.update_extract(
                {"is_active": False}, request.scope, request.user, provider_id, view.data_delete
            )
        return view.get_extract(request.scope, request.user, provider_id)


class ServiceController:
    @_list_schema("service_providers_services_list", ServiceList, "ProviderService", schema.ProviderServiceData)
    @_create_schema(request_of.CreateServiceSerializer, ServiceResponse)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=IsMember, POST=CanManage)])
    def collection(request: Request, provider_id: int) -> Response:
        if request.method == "POST":
            return _create_service(request, provider_id=provider_id)
        return _services(request, provider_id=provider_id)

    @_detail_schema(request_of.UpdateServiceSerializer, ServiceResponse, "ProviderServiceMessage", read=False)
    @api_view(["PATCH", "DELETE"])
    @permission_classes([CanManage])
    def detail(request: Request, service_id: int) -> Response:
        if request.method == "PATCH":
            return _update_service(request, service_id=service_id)
        view = ServiceView()
        return view.update_extract(
            {"is_active": False}, request.scope, request.user, service_id, view.data_delete
        )
