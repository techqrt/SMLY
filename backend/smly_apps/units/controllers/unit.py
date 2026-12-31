from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.organizations.serializers.request.society import ConfirmSerializer
from smly_apps.residents.access import CanViewFlats
from smly_apps.units.serializers.request import unit as inputs
from smly_apps.units.serializers.response import schema as outputs
from smly_apps.units.views import unit as views

TAGS = ["units"]
CanView = has_permission(Perm.unit_view)
CanManage = has_permission(Perm.unit_manage)

SOCIETY_FILTER = {"societyId": "society_id__exact", "isActive": "is_active__exact"}
BUILDING_FILTER = {**SOCIETY_FILTER, "buildingId": "building_id__exact"}
WING_FILTER = {**BUILDING_FILTER, "wingId": "wing_id__exact"}
FLAT_FILTER = {**WING_FILTER, "floorId": "floor_id__exact"}


def unit_controllers(resource, plural, create_serializer, update_serializer, data, sort_fields, filter_fields, view_permission=CanView):
    """Builds the list and detail endpoints of one resource."""
    name = resource.label
    view = views.UnitView(resource)
    list_serializer = get_all_serializer(f"{name}ListSerializer", sort_fields, filter_fields)
    response = envelope(name, data())

    @SerializerValidations(serializer=list_serializer).validate
    def get_all(request: Request) -> Response:
        return view.get_all_extract(request.params, request.scope, request.user)

    @SerializerValidations(serializer=create_serializer).validate
    def create(request: Request) -> Response:
        return view.create_extract(request.params.fields, request.scope, request.user)

    @SerializerValidations(serializer=update_serializer).validate
    def update(request: Request, unit_id: int) -> Response:
        return view.update_extract(request.params.changes, request.scope, request.user, unit_id)

    @SerializerValidations(serializer=ConfirmSerializer).validate
    def delete(request: Request, unit_id: int) -> Response:
        return view.delete_extract(request.params.confirm, request.scope, request.user, unit_id)

    @extend_schema(
        methods=["GET"],
        operation_id=f"units_{plural}_list",
        parameters=SwaggerPage.get_all_parameters(tuple(sort_fields), tuple(filter_fields)),
        responses=envelope(f"{name}List", page_of(name, data)),
        tags=TAGS,
    )
    @extend_schema(
        methods=["POST"], request=create_serializer,
        responses=SwaggerPage.response(response=response, status_code=201), tags=TAGS,
    )
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=view_permission, POST=CanManage)])
    def collection(request: Request) -> Response:
        return create(request) if request.method == "POST" else get_all(request)

    @extend_schema(methods=["GET"], responses=response, tags=TAGS)
    @extend_schema(methods=["PATCH"], request=update_serializer, responses=response, tags=TAGS)
    @extend_schema(
        methods=["DELETE"], parameters=[ConfirmSerializer], responses=envelope(f"{name}Message"), tags=TAGS
    )
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([by_method(GET=view_permission, PATCH=CanManage, DELETE=CanManage)])
    def detail(request: Request, unit_id: int) -> Response:
        if request.method == "PATCH":
            return update(request, unit_id=unit_id)
        if request.method == "DELETE":
            return delete(request, unit_id=unit_id)
        return view.get_extract(request.scope, request.user, unit_id)

    return collection, detail


buildings = unit_controllers(
    views.BUILDING, "buildings", inputs.CreateBuildingSerializer, inputs.UpdateBuildingSerializer,
    outputs.BuildingData, {"name": "name", "createdAt": "created_at"}, SOCIETY_FILTER,
)
wings = unit_controllers(
    views.WING, "wings", inputs.CreateWingSerializer, inputs.UpdateWingSerializer,
    outputs.WingData, {"name": "name", "createdAt": "created_at"}, BUILDING_FILTER,
)
floors = unit_controllers(
    views.FLOOR, "floors", inputs.CreateFloorSerializer, inputs.UpdateFloorSerializer,
    outputs.FloorData, {"number": "number", "createdAt": "created_at"}, WING_FILTER,
)
flats = unit_controllers(
    views.FLAT, "flats", inputs.CreateFlatSerializer, inputs.UpdateFlatSerializer,
    outputs.FlatData, {"number": "number", "areaSqft": "area_sqft", "createdAt": "created_at"}, FLAT_FILTER,
    view_permission=CanViewFlats,
)
