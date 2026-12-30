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
from smly_apps.service_providers.models import ServiceBooking
from smly_apps.service_providers.serializers.request import bookings as request_of
from smly_apps.service_providers.serializers.response import schema
from smly_apps.service_providers.views.bookings import BookingView, provider_of
from smly_apps.service_providers.views.invoices import InvoiceView
from smly_apps.service_providers.views.providers import ProviderView
from smly_apps.service_providers.views.reviews import ReviewView

TAGS = ["service-providers"]
CanManage = has_permission(Perm.provider_manage)
CanView = has_permission(Perm.provider_view, Perm.provider_manage)
IsProvider = has_role(Roles.service_provider)


def _list(name: str, sort: dict, filters: dict) -> tuple:
    return get_all_serializer(name, sort, filters), sort, filters


BOOKING_FILTERS = {
    "societyId": "society_id__exact", "providerId": "provider_id__exact", "flatId": "flat_id__exact",
    "status": "status__iexact",
}
BookingList = _list("BookingListSerializer", {"createdAt": "created_at"}, BOOKING_FILTERS)
ReviewList = _list("ReviewListSerializer", {"rating": "rating"}, {"rating": "rating__exact"})
InvoiceList = _list(
    "InvoiceListSerializer", {"invoiceDate": "invoice_date", "amount": "amount"},
    {"societyId": "society_id__exact", "providerId": "provider_id__exact", "status": "status__iexact"},
)

BookingResponse = envelope("Booking", schema.BookingData())
# Built once: three endpoints answer with it.
BookingListResponse = envelope("BookingList", page_of("Booking", schema.BookingData))
ReviewResponse = envelope("Review", schema.ReviewData())
InvoiceResponse = envelope("Invoice", schema.InvoiceData())


def _list_schema(operation_id: str, listing: tuple, name: str, item: type):
    return extend_schema(
        methods=["GET"], operation_id=operation_id,
        parameters=SwaggerPage.get_all_parameters(tuple(listing[1]), tuple(listing[2])),
        responses=envelope(f"{name}List", page_of(name, item)), tags=TAGS,
    )


def _bookings_schema(operation_id: str):
    return extend_schema(
        methods=["GET"], operation_id=operation_id,
        parameters=SwaggerPage.get_all_parameters(tuple(BookingList[1]), tuple(BookingList[2])),
        responses=BookingListResponse, tags=TAGS,
    )


def _write(request, response, status_code: int = 200):
    return extend_schema(
        methods=["POST"], request=request,
        responses=SwaggerPage.response(response=response, status_code=status_code), tags=TAGS,
    )


def _read(response):
    return extend_schema(methods=["GET"], responses=response, tags=TAGS)


@SerializerValidations(serializer=BookingList[0]).validate
def _bookings(request: Request) -> Response:
    return BookingView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=BookingList[0]).validate
def _assignments(request: Request, provider_id: int) -> Response:
    ProviderView().get_extract(request.scope, request.user, provider_id)
    queryset = ServiceBooking.objects.filter(provider_id=provider_id)
    return BookingView().get_all_extract(request.params, request.scope, request.user, queryset)


@SerializerValidations(serializer=BookingList[0]).validate
def _my_assignments(request: Request) -> Response:
    queryset = ServiceBooking.objects.filter(provider_of(request.scope, request.user))
    return BookingView().get_all_extract(request.params, request.scope, request.user, queryset)


@SerializerValidations(serializer=request_of.CreateBookingSerializer).validate
def _book(request: Request) -> Response:
    key = request.headers.get("Idempotency-Key", "")
    return BookingView().create_extract(request.params, key, request.scope, request.user)


@SerializerValidations(serializer=request_of.AcceptBookingSerializer).validate
def _accept(request: Request, booking_id: int) -> Response:
    return BookingView().accept_extract(request.params, request.scope, request.user, booking_id)


@SerializerValidations(serializer=request_of.DeclineBookingSerializer).validate
def _decline(request: Request, booking_id: int) -> Response:
    return BookingView().decline_extract(request.params, request.scope, request.user, booking_id)


@SerializerValidations(serializer=request_of.CompleteBookingSerializer).validate
def _complete(request: Request, booking_id: int) -> Response:
    return BookingView().complete_extract(request.params, request.scope, request.user, booking_id)


@SerializerValidations(serializer=request_of.BookingPaymentSerializer).validate
def _payment(request: Request, booking_id: int) -> Response:
    return BookingView().payment_extract(request.params, request.scope, request.user, booking_id)


@SerializerValidations(serializer=request_of.ServiceReviewSerializer).validate
def _review(request: Request, booking_id: int) -> Response:
    return ReviewView().create_extract(request.params, request.scope, request.user, booking_id)


@SerializerValidations(serializer=ReviewList[0]).validate
def _reviews(request: Request, provider_id: int) -> Response:
    return ReviewView().get_all_extract(request.params, request.scope, request.user, provider_id)


@SerializerValidations(serializer=request_of.HideReviewSerializer).validate
def _hide(request: Request, review_id: int) -> Response:
    return ReviewView().hide_extract(request.params, request.scope, request.user, review_id)


@SerializerValidations(serializer=InvoiceList[0]).validate
def _invoices(request: Request) -> Response:
    return InvoiceView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=request_of.CreateInvoiceSerializer).validate
def _create_invoice(request: Request) -> Response:
    return InvoiceView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=request_of.InvoiceFileSerializer).validate
def _invoice_file(request: Request, invoice_id: int) -> Response:
    return InvoiceView().add_file_extract(request.params.file, request.scope, request.user, invoice_id)


@SerializerValidations(serializer=request_of.InvoiceExpenseSerializer).validate
def _invoice_expense(request: Request, invoice_id: int) -> Response:
    return InvoiceView().expense_extract(request.params, request.scope, request.user, invoice_id)


class BookingController:
    @_bookings_schema("service_bookings_list")
    @_write(request_of.CreateBookingSerializer, BookingResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([IsMember])
    def collection(request: Request) -> Response:
        return _book(request) if request.method == "POST" else _bookings(request)

    @_read(BookingResponse)
    @api_view(["GET"])
    @permission_classes([IsMember])
    def detail(request: Request, booking_id: int) -> Response:
        return BookingView().get_extract(request.scope, request.user, booking_id)

    @_write(request_of.AcceptBookingSerializer, BookingResponse)
    @api_view(["POST"])
    @permission_classes([IsProvider])
    def accept(request: Request, booking_id: int) -> Response:
        return _accept(request, booking_id=booking_id)

    @_write(request_of.DeclineBookingSerializer, BookingResponse)
    @api_view(["POST"])
    @permission_classes([IsProvider])
    def decline(request: Request, booking_id: int) -> Response:
        return _decline(request, booking_id=booking_id)

    @_write(request_of.CompleteBookingSerializer, BookingResponse)
    @api_view(["POST"])
    @permission_classes([IsProvider])
    def complete(request: Request, booking_id: int) -> Response:
        return _complete(request, booking_id=booking_id)

    @_write(None, BookingResponse)
    @api_view(["POST"])
    @permission_classes([IsMember])
    def cancel(request: Request, booking_id: int) -> Response:
        return BookingView().cancel_extract(request.scope, request.user, booking_id)

    @_write(request_of.BookingPaymentSerializer, BookingResponse)
    @api_view(["POST"])
    @permission_classes([IsMember])
    def record_payment(request: Request, booking_id: int) -> Response:
        return _payment(request, booking_id=booking_id)

    @_write(request_of.ServiceReviewSerializer, ReviewResponse, 201)
    @api_view(["POST"])
    @permission_classes([IsMember])
    def review(request: Request, booking_id: int) -> Response:
        return _review(request, booking_id=booking_id)

    @_bookings_schema("service_providers_assignments_list")
    @api_view(["GET"])
    @permission_classes([CanView])
    def assignments(request: Request, provider_id: int) -> Response:
        return _assignments(request, provider_id=provider_id)

    @_bookings_schema("service_providers_my_assignments")
    @api_view(["GET"])
    @permission_classes([IsProvider])
    def my_assignments(request: Request) -> Response:
        return _my_assignments(request)


class ReviewController:
    @_list_schema("service_providers_reviews_list", ReviewList, "Review", schema.ReviewData)
    @api_view(["GET"])
    @permission_classes([IsMember])
    def of_provider(request: Request, provider_id: int) -> Response:
        return _reviews(request, provider_id=provider_id)

    @_write(request_of.HideReviewSerializer, ReviewResponse)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def hide(request: Request, review_id: int) -> Response:
        return _hide(request, review_id=review_id)

    @_write(None, ReviewResponse)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def unhide(request: Request, review_id: int) -> Response:
        return ReviewView().unhide_extract(request.scope, request.user, review_id)


class InvoiceController:
    @_list_schema("provider_invoices_list", InvoiceList, "Invoice", schema.InvoiceData)
    @_write(request_of.CreateInvoiceSerializer, InvoiceResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanManage, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create_invoice(request) if request.method == "POST" else _invoices(request)

    @_read(InvoiceResponse)
    @api_view(["GET"])
    @permission_classes([CanManage])
    def detail(request: Request, invoice_id: int) -> Response:
        return InvoiceView().get_extract(request.scope, invoice_id)

    @extend_schema(
        request={"multipart/form-data": request_of.InvoiceFileSerializer},
        responses=SwaggerPage.response(response=envelope("InvoiceFile"), status_code=201), tags=TAGS,
    )
    @api_view(["POST"])
    @parser_classes([MultiPartParser])
    @permission_classes([CanManage])
    def upload_file(request: Request, invoice_id: int) -> Response:
        return _invoice_file(request, invoice_id=invoice_id)

    @_read(envelope("InvoiceFileLink"))
    @api_view(["GET"])
    @permission_classes([CanManage])
    def file_link(request: Request, invoice_id: int) -> Response:
        return InvoiceView().link_extract(request.scope, request.user, invoice_id)

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY}, tags=TAGS)
    @api_view(["GET"])
    @permission_classes([AllowAny])
    def download(request: Request, token: str):
        return InvoiceView().download_extract(token)

    @_write(None, InvoiceResponse)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def cancel(request: Request, invoice_id: int) -> Response:
        return InvoiceView().cancel_extract(request.scope, request.user, invoice_id)

    @_write(request_of.InvoiceExpenseSerializer, InvoiceResponse, 201)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def create_expense(request: Request, invoice_id: int) -> Response:
        return _invoice_expense(request, invoice_id=invoice_id)
