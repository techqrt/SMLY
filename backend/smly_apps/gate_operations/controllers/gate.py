from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.gate_operations.serializers.request import gate as request_of
from smly_apps.gate_operations.serializers.response import gate as schema
from smly_apps.gate_operations.views.deliveries import DeliveryView
from smly_apps.gate_operations.views.movements import MovementView
from smly_apps.gate_operations.views.resident_vehicles import ResidentVehicleView
from smly_apps.gate_operations.views.vehicles import VehicleView
from smly_apps.visitors.access import CanSeeVisits, IsApprovingResident

TAGS = ["gate-operations"]
CanRegister = has_permission(Perm.visitor_register)
SORT = {"createdAt": "created_at"}
BASE_FILTERS = {"societyId": "society_id__exact", "flatId": "flat_id__exact"}


def _list(name: str, filters: dict) -> tuple:
    filters = {**BASE_FILTERS, **filters}
    return get_all_serializer(name, SORT, filters), filters


DeliveryList = _list("DeliveryListSerializer", {"status": "status__iexact", "kind": "kind__iexact"})
VehicleList = _list("VehicleListSerializer", {"plate": "plate__iexact", "status": "status__iexact"})
ResidentVehicleList = _list("ResidentVehicleListSerializer", {"plate": "plate__iexact"})
MovementList = _list("MovementListSerializer", {"status": "status__iexact", "direction": "direction__iexact"})

DeliveryResponse = envelope("Delivery", schema.DeliveryData())
VehicleResponse = envelope("Vehicle", schema.VehicleData())
MovementResponse = envelope("Movement", schema.MovementData())
ResidentVehicleResponse = envelope("ResidentVehicle", schema.ResidentVehicleData())


def _list_schema(operation_id: str, listing: tuple, name: str, item: type):
    return extend_schema(
        methods=["GET"], operation_id=operation_id,
        parameters=SwaggerPage.get_all_parameters(tuple(SORT), tuple(listing[1])),
        responses=envelope(f"{name}List", page_of(name, item)), tags=TAGS,
    )


def _write(request, response, status_code: int = 200):
    return extend_schema(
        methods=["POST"], request=request,
        responses=SwaggerPage.response(response=response, status_code=status_code), tags=TAGS,
    )


def _read(response):
    return extend_schema(methods=["GET"], responses=response, tags=TAGS)


@SerializerValidations(serializer=DeliveryList[0]).validate
def _deliveries(request: Request) -> Response:
    return DeliveryView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.CreateDeliverySerializer).validate
def _create_delivery(request: Request) -> Response:
    key = request.headers.get("Idempotency-Key", "")
    return DeliveryView().create_extract(request.params, key, request.scope, request.user)


@SerializerValidations(serializer=request_of.ReceiveSerializer).validate
def _receive(request: Request, delivery_id: int) -> Response:
    return DeliveryView().received_extract(request.params, request.scope, request.user, delivery_id)


@SerializerValidations(serializer=VehicleList[0]).validate
def _vehicles(request: Request) -> Response:
    return VehicleView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.CreateVehicleSerializer).validate
def _create_vehicle(request: Request) -> Response:
    key = request.headers.get("Idempotency-Key", "")
    return VehicleView().create_extract(request.params, key, request.scope, request.user)


@SerializerValidations(serializer=request_of.VehiclePhotoSerializer).validate
def _vehicle_photo(request: Request, vehicle_id: int) -> Response:
    return VehicleView().add_photo_extract(request.params.file, request.scope, request.user, vehicle_id)


@SerializerValidations(serializer=ResidentVehicleList[0]).validate
def _resident_vehicles(request: Request) -> Response:
    return ResidentVehicleView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.CreateResidentVehicleSerializer).validate
def _create_resident_vehicle(request: Request) -> Response:
    return ResidentVehicleView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=MovementList[0]).validate
def _movements(request: Request) -> Response:
    return MovementView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.CreateMovementSerializer).validate
def _create_movement(request: Request) -> Response:
    key = request.headers.get("Idempotency-Key", "")
    return MovementView().create_extract(request.params, key, request.scope, request.user)


class DeliveryController:
    @_list_schema("gate_deliveries_list", DeliveryList, "Delivery", schema.DeliveryData)
    @_write(request_of.CreateDeliverySerializer, DeliveryResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanSeeVisits, POST=CanRegister)])
    def collection(request: Request) -> Response:
        return _create_delivery(request) if request.method == "POST" else _deliveries(request)

    @_read(DeliveryResponse)
    @api_view(["GET"])
    @permission_classes([CanSeeVisits])
    def detail(request: Request, delivery_id: int) -> Response:
        return DeliveryView().get_extract(request.scope, request.user, delivery_id)

    @_write(None, DeliveryResponse)
    @api_view(["POST"])
    @permission_classes([CanRegister])
    def check_in(request: Request, delivery_id: int) -> Response:
        return DeliveryView().move_extract(request.scope, request.user, delivery_id, True)

    @_write(None, DeliveryResponse)
    @api_view(["POST"])
    @permission_classes([CanRegister])
    def check_out(request: Request, delivery_id: int) -> Response:
        return DeliveryView().move_extract(request.scope, request.user, delivery_id, False)

    @_write(None, DeliveryResponse)
    @api_view(["POST"])
    @permission_classes([CanRegister])
    def leave_at_gate(request: Request, delivery_id: int) -> Response:
        return DeliveryView().leave_extract(request.scope, request.user, delivery_id)

    @_write(request_of.ReceiveSerializer, DeliveryResponse)
    @api_view(["POST"])
    @permission_classes([CanSeeVisits])
    def confirm_received(request: Request, delivery_id: int) -> Response:
        return _receive(request, delivery_id=delivery_id)

    @_write(None, DeliveryResponse)
    @api_view(["POST"])
    @permission_classes([IsApprovingResident])
    def approve(request: Request, delivery_id: int) -> Response:
        return DeliveryView().decide_extract(request.scope, request.user, delivery_id, True)

    @_write(None, DeliveryResponse)
    @api_view(["POST"])
    @permission_classes([IsApprovingResident])
    def reject(request: Request, delivery_id: int) -> Response:
        return DeliveryView().decide_extract(request.scope, request.user, delivery_id, False)


    @_write(None, DeliveryResponse)
    @api_view(["POST"])
    @permission_classes([CanRegister])
    def cancel(request: Request, delivery_id: int) -> Response:
        return DeliveryView().cancel_extract(request.scope, request.user, delivery_id)


class VehicleController:
    @_list_schema("gate_vehicles_list", VehicleList, "Vehicle", schema.VehicleData)
    @_write(request_of.CreateVehicleSerializer, VehicleResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanSeeVisits, POST=CanRegister)])
    def collection(request: Request) -> Response:
        return _create_vehicle(request) if request.method == "POST" else _vehicles(request)

    @_read(VehicleResponse)
    @api_view(["GET"])
    @permission_classes([CanSeeVisits])
    def detail(request: Request, vehicle_id: int) -> Response:
        return VehicleView().get_extract(request.scope, request.user, vehicle_id)

    @_write(None, VehicleResponse)
    @api_view(["POST"])
    @permission_classes([CanRegister])
    def check_in(request: Request, vehicle_id: int) -> Response:
        return VehicleView().move_extract(request.scope, request.user, vehicle_id, True)

    @_write(None, VehicleResponse)
    @api_view(["POST"])
    @permission_classes([CanRegister])
    def check_out(request: Request, vehicle_id: int) -> Response:
        return VehicleView().move_extract(request.scope, request.user, vehicle_id, False)

    @extend_schema(
        request={"multipart/form-data": request_of.VehiclePhotoSerializer},
        responses=SwaggerPage.response(response=envelope("VehiclePhoto"), status_code=201), tags=TAGS,
    )
    @api_view(["POST"])
    @parser_classes([MultiPartParser])
    @permission_classes([CanRegister])
    def upload_photo(request: Request, vehicle_id: int) -> Response:
        return _vehicle_photo(request, vehicle_id=vehicle_id)

    @_read(envelope("VehiclePhotoLink"))
    @api_view(["GET"])
    @permission_classes([CanSeeVisits])
    def photo(request: Request, vehicle_id: int) -> Response:
        return VehicleView().photo_link_extract(request.scope, request.user, vehicle_id)

    @_write(None, VehicleResponse)
    @api_view(["POST"])
    @permission_classes([IsApprovingResident])
    def approve(request: Request, vehicle_id: int) -> Response:
        return VehicleView().decide_extract(request.scope, request.user, vehicle_id, True)

    @_write(None, VehicleResponse)
    @api_view(["POST"])
    @permission_classes([IsApprovingResident])
    def reject(request: Request, vehicle_id: int) -> Response:
        return VehicleView().decide_extract(request.scope, request.user, vehicle_id, False)


    @_write(None, VehicleResponse)
    @api_view(["POST"])
    @permission_classes([CanRegister])
    def cancel(request: Request, vehicle_id: int) -> Response:
        return VehicleView().cancel_extract(request.scope, request.user, vehicle_id)


class ResidentVehicleController:
    @_list_schema("gate_resident_vehicles_list", ResidentVehicleList, "ResidentVehicle", schema.ResidentVehicleData)
    @_write(request_of.CreateResidentVehicleSerializer, ResidentVehicleResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanSeeVisits, POST=IsApprovingResident)])
    def collection(request: Request) -> Response:
        return _create_resident_vehicle(request) if request.method == "POST" else _resident_vehicles(request)

    @_write(None, envelope("ResidentVehicleRemoved"))
    @api_view(["POST"])
    @permission_classes([IsApprovingResident])
    def remove(request: Request, resident_vehicle_id: int) -> Response:
        return ResidentVehicleView().remove_extract(request.scope, request.user, resident_vehicle_id)


class MovementController:
    @_list_schema("gate_movements_list", MovementList, "Movement", schema.MovementData)
    @_write(request_of.CreateMovementSerializer, MovementResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanSeeVisits, POST=CanRegister)])
    def collection(request: Request) -> Response:
        return _create_movement(request) if request.method == "POST" else _movements(request)

    @_read(MovementResponse)
    @api_view(["GET"])
    @permission_classes([CanSeeVisits])
    def detail(request: Request, movement_id: int) -> Response:
        return MovementView().get_extract(request.scope, request.user, movement_id)

    @_write(None, MovementResponse)
    @api_view(["POST"])
    @permission_classes([IsApprovingResident])
    def approve(request: Request, movement_id: int) -> Response:
        return MovementView().decide_extract(request.scope, request.user, movement_id, True)

    @_write(None, MovementResponse)
    @api_view(["POST"])
    @permission_classes([IsApprovingResident])
    def reject(request: Request, movement_id: int) -> Response:
        return MovementView().decide_extract(request.scope, request.user, movement_id, False)

    @_write(None, MovementResponse)
    @api_view(["POST"])
    @permission_classes([CanRegister])
    def cancel(request: Request, movement_id: int) -> Response:
        return MovementView().cancel_extract(request.scope, request.user, movement_id)

    @_write(None, MovementResponse)
    @api_view(["POST"])
    @permission_classes([CanRegister])
    def moved(request: Request, movement_id: int) -> Response:
        return MovementView().moved_extract(request.scope, request.user, movement_id)
