from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly.constants import Roles
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import has_role
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.organizations.serializers.request.organization import (
    UpdateOrganizationSerializer,
    UpdateSettingsSerializer,
)
from smly_apps.organizations.serializers.response.schema import OrganizationData, SettingsData
from smly_apps.organizations.views.organization import OrganizationView

TAGS = ["super-admin"]
IsRwpAdmin = has_role(Roles.rwp_super_admin)
ListSerializer = get_all_serializer("OrganizationListSerializer", sort_fields={"name": "name"})
OrganizationResponse = envelope("Organization", OrganizationData())
SettingsResponse = envelope("OrganizationSettings", SettingsData())


@SerializerValidations(serializer=UpdateOrganizationSerializer).validate
def _update(request: Request, organization_id: int) -> Response:
    return OrganizationView().update_extract(request.params.changes, request.scope, request.user, organization_id)


@SerializerValidations(serializer=UpdateSettingsSerializer).validate
def _update_settings(request: Request) -> Response:
    return OrganizationView().update_settings_extract(request.params.changes, request.scope, request.user)


class OrganizationController:
    @extend_schema(
        operation_id="super_admin_organizations_list",
        parameters=SwaggerPage.get_all_parameters(sort_fields=("name",)),
        responses=envelope("Organizations", page_of("Organization", OrganizationData)),
        tags=TAGS,
    )
    @api_view(["GET"])
    @permission_classes([IsRwpAdmin])
    @SerializerValidations(serializer=ListSerializer).validate
    def get_all(request: Request) -> Response:
        return OrganizationView().get_all_extract(request.params, request.scope)

    @extend_schema(methods=["GET"], responses=OrganizationResponse, tags=TAGS)
    @extend_schema(
        methods=["PATCH"], request=UpdateOrganizationSerializer, responses=OrganizationResponse, tags=TAGS
    )
    @api_view(["GET", "PATCH"])
    @permission_classes([IsRwpAdmin])
    def detail(request: Request, organization_id: int) -> Response:
        if request.method == "PATCH":
            return _update(request, organization_id=organization_id)
        return OrganizationView().get_extract(request.scope, organization_id)

    @extend_schema(methods=["GET"], responses=SettingsResponse, tags=TAGS)
    @extend_schema(methods=["PATCH"], request=UpdateSettingsSerializer, responses=SettingsResponse, tags=TAGS)
    @api_view(["GET", "PATCH"])
    @permission_classes([IsRwpAdmin])
    def settings(request: Request) -> Response:
        if request.method == "PATCH":
            return _update_settings(request)
        return OrganizationView().get_settings_extract(request.scope)
