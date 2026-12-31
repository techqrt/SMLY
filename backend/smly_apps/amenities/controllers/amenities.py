from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.amenities.access import CanRead
from smly_apps.amenities.serializers.request import amenities as request_of
from smly_apps.amenities.serializers.response import schema
from smly_apps.amenities.views.amenities import AmenityView
from smly_apps.amenities.views.bookings import BookingView
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of

TAGS = ["amenities"]
CanManage = has_permission(Perm.amenity_manage)

SORT = {"name": "name"}
FILTERS = {"societyId": "society_id__exact", "isActive": "is_active__exact"}
AmenityList = get_all_serializer("AmenityListSerializer", SORT, FILTERS)
BOOKING_SORT = {"startsAt": "starts_at", "createdAt": "created_at"}
BOOKING_FILTERS = {
    "societyId": "society_id__exact", "amenityId": "amenity_id__exact", "flatId": "flat_id__exact",
    "status": "status__iexact",
}
BookingList = get_all_serializer("AmenityBookingListSerializer", BOOKING_SORT, BOOKING_FILTERS)

AmenityResponse = envelope("Amenity", schema.AmenityData())
AmenityListResponse = envelope("AmenityList", page_of("Amenity", schema.AmenityData))
AvailabilityResponse = envelope("AmenityAvailability", schema.AvailabilityData())
BookingResponse = envelope("AmenityBooking", schema.AmenityBookingData())
BookingListResponse = envelope("AmenityBookingList", page_of("AmenityBooking", schema.AmenityBookingData))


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


@SerializerValidations(serializer=AmenityList).validate
def _amenities(request: Request) -> Response:
    return AmenityView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.CreateAmenitySerializer).validate
def _create(request: Request) -> Response:
    return AmenityView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.UpdateAmenitySerializer).validate
def _update(request: Request, amenity_id: int) -> Response:
    return AmenityView().update_extract(request.params.changes, request.scope, request.user, amenity_id)


@SerializerValidations(serializer=request_of.AvailabilitySerializer).validate
def _availability(request: Request, amenity_id: int) -> Response:
    return AmenityView().availability_extract(request.params, request.scope, request.user, amenity_id)


def _listing(mine: bool):
    @SerializerValidations(serializer=BookingList).validate
    def get(request: Request) -> Response:
        return BookingView().get_all_extract(request.params, request.scope, request.user, mine)

    return get


_bookings, _my_bookings = _listing(False), _listing(True)


@SerializerValidations(serializer=request_of.CreateAmenityBookingSerializer).validate
def _book(request: Request) -> Response:
    return BookingView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.MoveAmenityBookingSerializer).validate
def _move(request: Request, booking_id: int) -> Response:
    return BookingView().move_extract(request.params, request.scope, request.user, booking_id)


@SerializerValidations(serializer=request_of.AmenityRejectSerializer).validate
def _reject(request: Request, booking_id: int) -> Response:
    return BookingView().reject_extract(request.params, request.scope, request.user, booking_id)


@SerializerValidations(serializer=request_of.AmenityCancelSerializer).validate
def _cancel(request: Request, booking_id: int) -> Response:
    return BookingView().cancel_extract(request.params, request.scope, request.user, booking_id)


class AmenityController:
    @_list_schema("amenities_list", SORT, FILTERS, AmenityListResponse)
    @_write(request_of.CreateAmenitySerializer, AmenityResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanRead, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create(request) if request.method == "POST" else _amenities(request)

    @extend_schema(methods=["GET"], responses=AmenityResponse, tags=TAGS)
    @_write(request_of.UpdateAmenitySerializer, AmenityResponse, method="PATCH")
    @extend_schema(
        methods=["DELETE"], responses=AmenityResponse, tags=TAGS,
        parameters=[OpenApiParameter("confirm", OpenApiTypes.BOOL)],
    )
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([by_method(GET=CanRead, PATCH=CanManage, DELETE=CanManage)])
    def detail(request: Request, amenity_id: int) -> Response:
        if request.method == "PATCH":
            return _update(request, amenity_id=amenity_id)
        view = AmenityView()
        if request.method == "DELETE":
            changes = {"is_active": False, "confirm": request.query_params.get("confirm") == "true"}
            return view.update_extract(changes, request.scope, request.user, amenity_id, view.data_delete)
        return view.get_extract(request.scope, request.user, amenity_id)

    @extend_schema(
        methods=["GET"], responses=AvailabilityResponse, tags=TAGS,
        parameters=[OpenApiParameter("date", OpenApiTypes.DATE, required=True)],
    )
    @api_view(["GET"])
    @permission_classes([CanRead])
    def availability(request: Request, amenity_id: int) -> Response:
        return _availability(request, amenity_id=amenity_id)


class BookingController:
    @_list_schema("amenity_bookings_list", BOOKING_SORT, BOOKING_FILTERS, BookingListResponse)
    @_write(request_of.CreateAmenityBookingSerializer, BookingResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([CanRead])
    def collection(request: Request) -> Response:
        return _book(request) if request.method == "POST" else _bookings(request)

    @_list_schema("amenities_my_bookings", BOOKING_SORT, BOOKING_FILTERS, BookingListResponse)
    @api_view(["GET"])
    @permission_classes([CanRead])
    def mine(request: Request) -> Response:
        return _my_bookings(request)

    @extend_schema(methods=["GET"], responses=BookingResponse, tags=TAGS)
    @_write(request_of.MoveAmenityBookingSerializer, BookingResponse, method="PATCH")
    @api_view(["GET", "PATCH"])
    @permission_classes([by_method(GET=CanRead, PATCH=CanManage)])
    def detail(request: Request, booking_id: int) -> Response:
        if request.method == "PATCH":
            return _move(request, booking_id=booking_id)
        return BookingView().get_extract(request.scope, request.user, booking_id)

    @extend_schema(request=None, responses=BookingResponse, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def approve(request: Request, booking_id: int) -> Response:
        return BookingView().approve_extract(request.scope, request.user, booking_id)

    @_write(request_of.AmenityRejectSerializer, BookingResponse)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def reject(request: Request, booking_id: int) -> Response:
        return _reject(request, booking_id=booking_id)

    @_write(request_of.AmenityCancelSerializer, BookingResponse)
    @api_view(["POST"])
    @permission_classes([CanRead])
    def cancel(request: Request, booking_id: int) -> Response:
        return _cancel(request, booking_id=booking_id)
