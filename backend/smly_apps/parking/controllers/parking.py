from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.gate_operations.serializers.request import gate as gate_request
from smly_apps.gate_operations.serializers.response import gate as gate_schema
from smly_apps.parking.access import CanRead
from smly_apps.parking.serializers.request import parking as request_of
from smly_apps.parking.serializers.response import schema
from smly_apps.parking.views.allocations import AllocationView
from smly_apps.parking.views.slots import SlotView
from smly_apps.parking.views.vehicles import ParkingVehicleView
from smly_apps.visitors.access import IsApprovingResident

TAGS = ["parking"]
CanView = has_permission(Perm.parking_view, Perm.parking_manage)
CanManage = has_permission(Perm.parking_manage)

SLOT_SORT = {"number": "number"}
SLOT_FILTERS = {"societyId": "society_id__exact", "isActive": "is_active__exact", "slotType": "slot_type__iexact"}
SlotList = get_all_serializer("ParkingSlotListSerializer", SLOT_SORT, SLOT_FILTERS)
ALLOCATION_FILTERS = {
    "societyId": "society_id__exact", "flatId": "flat_id__exact", "slotId": "slot_id__exact",
    "ended": "ended_at__isnull",
}
AllocationList = get_all_serializer("ParkingAllocationListSerializer", {}, ALLOCATION_FILTERS)
VEHICLE_FILTERS = {"societyId": "society_id__exact", "flatId": "flat_id__exact", "plate": "plate__iexact"}
VehicleList = get_all_serializer("ParkingVehicleListSerializer", {}, VEHICLE_FILTERS)

SlotResponse = envelope("ParkingSlot", schema.ParkingSlotData())
SlotListResponse = envelope("ParkingSlotList", page_of("ParkingSlot", schema.ParkingSlotData))
AllocationResponse = envelope("ParkingAllocation", schema.ParkingAllocationData())
AllocationListResponse = envelope(
    "ParkingAllocationList", page_of("ParkingAllocation", schema.ParkingAllocationData)
)
VehicleResponse = envelope("ParkingVehicle", gate_schema.ResidentVehicleData())
VehicleListResponse = envelope("ParkingVehicleList", page_of("ParkingVehicle", gate_schema.ResidentVehicleData))
VehicleMessage = envelope("ParkingVehicleMessage")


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


@SerializerValidations(serializer=SlotList).validate
def _slots(request: Request) -> Response:
    return SlotView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=request_of.CreateParkingSlotSerializer).validate
def _create_slot(request: Request) -> Response:
    return SlotView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.UpdateParkingSlotSerializer).validate
def _update_slot(request: Request, slot_id: int) -> Response:
    return SlotView().update_extract(request.params.changes, request.scope, request.user, slot_id)


@SerializerValidations(serializer=AllocationList).validate
def _allocations(request: Request) -> Response:
    return AllocationView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.CreateAllocationSerializer).validate
def _allocate(request: Request) -> Response:
    return AllocationView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.UpdateAllocationSerializer).validate
def _update_allocation(request: Request, allocation_id: int) -> Response:
    return AllocationView().update_extract(request.params.changes, request.scope, request.user, allocation_id)


@SerializerValidations(serializer=VehicleList).validate
def _vehicles(request: Request) -> Response:
    return ParkingVehicleView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=gate_request.CreateResidentVehicleSerializer).validate
def _add_vehicle(request: Request) -> Response:
    return ParkingVehicleView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.UpdateParkingVehicleSerializer).validate
def _update_vehicle(request: Request, vehicle_id: int) -> Response:
    return ParkingVehicleView().update_extract(request.params.changes, request.scope, request.user, vehicle_id)


class SlotController:
    @_list_schema("parking_slots_list", SLOT_SORT, SLOT_FILTERS, SlotListResponse)
    @_write(request_of.CreateParkingSlotSerializer, SlotResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanView, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create_slot(request) if request.method == "POST" else _slots(request)

    @extend_schema(methods=["GET"], responses=SlotResponse, tags=TAGS)
    @_write(request_of.UpdateParkingSlotSerializer, SlotResponse, method="PATCH")
    @extend_schema(methods=["DELETE"], responses=SlotResponse, tags=TAGS)
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([by_method(GET=CanView, PATCH=CanManage, DELETE=CanManage)])
    def detail(request: Request, slot_id: int) -> Response:
        if request.method == "PATCH":
            return _update_slot(request, slot_id=slot_id)
        view = SlotView()
        if request.method == "DELETE":
            return view.update_extract(
                {"is_active": False}, request.scope, request.user, slot_id, view.data_delete
            )
        return view.get_extract(request.scope, slot_id)


class AllocationController:
    @_list_schema("parking_allocations_list", {}, ALLOCATION_FILTERS, AllocationListResponse)
    @_write(request_of.CreateAllocationSerializer, AllocationResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanRead, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _allocate(request) if request.method == "POST" else _allocations(request)

    @extend_schema(methods=["GET"], responses=AllocationResponse, tags=TAGS)
    @_write(request_of.UpdateAllocationSerializer, AllocationResponse, method="PATCH")
    @extend_schema(methods=["DELETE"], responses=AllocationResponse, tags=TAGS)
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([by_method(GET=CanRead, PATCH=CanManage, DELETE=CanManage)])
    def detail(request: Request, allocation_id: int) -> Response:
        if request.method == "PATCH":
            return _update_allocation(request, allocation_id=allocation_id)
        if request.method == "DELETE":
            return AllocationView().end_extract(request.scope, request.user, allocation_id)
        return AllocationView().get_extract(request.scope, request.user, allocation_id)


class VehicleController:
    @_list_schema("parking_vehicles_list", {}, VEHICLE_FILTERS, VehicleListResponse)
    @_write(gate_request.CreateResidentVehicleSerializer, VehicleResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanRead, POST=IsApprovingResident)])
    def collection(request: Request) -> Response:
        return _add_vehicle(request) if request.method == "POST" else _vehicles(request)

    @_write(request_of.UpdateParkingVehicleSerializer, VehicleResponse, method="PATCH")
    @extend_schema(methods=["DELETE"], responses=VehicleMessage, tags=TAGS)
    @api_view(["PATCH", "DELETE"])
    @permission_classes([CanRead])
    def detail(request: Request, vehicle_id: int) -> Response:
        if request.method == "PATCH":
            return _update_vehicle(request, vehicle_id=vehicle_id)
        return ParkingVehicleView().remove_extract(request.scope, request.user, vehicle_id)
