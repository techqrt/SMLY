from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import IsMember, by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.payments.serializers.request.payment import (
    AccountSerializer,
    InitiateSerializer,
    ReconcileRunSerializer,
    RefundSerializer,
    SocietyQuerySerializer,
    VerifySerializer,
)
from smly_apps.payments.serializers.response import schema
from smly_apps.payments.throttles import PaymentThrottle, WebhookThrottle
from smly_apps.payments.views.account import AccountView
from smly_apps.payments.views.checkout import CheckoutView
from smly_apps.payments.views.staff import RefundView, TransactionView
from smly_apps.payments.views.webhook import WebhookView

TAGS = ["payments"]
CanView = has_permission(Perm.payment_view)
CanRefund = has_permission(Perm.payment_refund)
CanReconcile = has_permission(Perm.payment_reconcile)
CanConfigure = has_permission(Perm.payment_configure)

TRANSACTION_SORT = {"createdAt": "created_at", "amount": "amount"}
TRANSACTION_FILTER = {"societyId": "society_id__exact", "billId": "bill_id__exact", "status": "status__iexact"}
REFUND_SORT = {"createdAt": "created_at", "amount": "amount"}
REFUND_FILTER = {
    "societyId": "society_id__exact", "transactionId": "transaction_id__exact", "status": "status__iexact"
}
TransactionList = get_all_serializer("TransactionListSerializer", TRANSACTION_SORT, TRANSACTION_FILTER)
RefundList = get_all_serializer("RefundListSerializer", REFUND_SORT, REFUND_FILTER)
AccountResponse = envelope("GatewayAccount", schema.GatewayAccountData())
TransactionResponse = envelope("GatewayTransaction", schema.TransactionData())
RefundResponse = envelope("Refund", schema.RefundData())
KEY_HEADER = OpenApiParameter("Idempotency-Key", OpenApiTypes.STR, OpenApiParameter.HEADER, required=True)


def _list_schema(operation_id: str, sort: dict, filters: dict, name: str, item: type):
    return extend_schema(
        methods=["GET"],
        operation_id=operation_id,
        parameters=SwaggerPage.get_all_parameters(tuple(sort), tuple(filters)),
        responses=envelope(f"{name}List", page_of(name, item)),
        tags=TAGS,
    )


def _write_schema(method: str, request, response, status_code: int = 200, **kwargs):
    return extend_schema(
        methods=[method], request=request,
        responses=SwaggerPage.response(response=response, status_code=status_code), tags=TAGS, **kwargs,
    )


@SerializerValidations(serializer=SocietyQuerySerializer).validate
def _account(request: Request) -> Response:
    return AccountView().get_extract(request.scope, request.params.society_id)


@SerializerValidations(serializer=AccountSerializer).validate
def _save_account(request: Request) -> Response:
    return AccountView().save_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=InitiateSerializer).validate
def _initiate(request: Request) -> Response:
    return CheckoutView().initiate_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=VerifySerializer).validate
def _verify(request: Request) -> Response:
    return CheckoutView().verify_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=TransactionList).validate
def _mine(request: Request) -> Response:
    return CheckoutView().my_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=TransactionList).validate
def _transactions(request: Request) -> Response:
    return TransactionView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=RefundList).validate
def _refunds(request: Request) -> Response:
    return RefundView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=RefundSerializer).validate
def _refund(request: Request) -> Response:
    key = request.headers.get("Idempotency-Key", "")
    return RefundView().create_extract(request.params, key, request.scope, request.user)


@SerializerValidations(serializer=ReconcileRunSerializer).validate
def _run(request: Request) -> Response:
    return TransactionView().run_extract(request.params, request.scope)


class AccountController:
    @extend_schema(
        methods=["GET"], operation_id="payments_account_get",
        parameters=[OpenApiParameter("society_id", int, required=True)], responses=AccountResponse, tags=TAGS,
    )
    @_write_schema("PUT", AccountSerializer, AccountResponse)
    @api_view(["GET", "PUT"])
    @permission_classes([by_method(GET=CanConfigure, PUT=CanConfigure)])
    def detail(request: Request) -> Response:
        return _save_account(request) if request.method == "PUT" else _account(request)


class CheckoutController:
    @_write_schema("POST", InitiateSerializer, envelope("Order", schema.OrderData()), 201)
    @api_view(["POST"])
    @permission_classes([IsMember])
    @throttle_classes([PaymentThrottle])
    def initiate(request: Request) -> Response:
        return _initiate(request)

    @_write_schema("POST", VerifySerializer, envelope("Verification", schema.VerifyData()))
    @api_view(["POST"])
    @permission_classes([IsMember])
    @throttle_classes([PaymentThrottle])
    def verify(request: Request) -> Response:
        return _verify(request)

    @_list_schema(
        "payments_my_transactions", TRANSACTION_SORT, TRANSACTION_FILTER, "MyTransaction", schema.MyTransactionData
    )
    @api_view(["GET"])
    @permission_classes([IsMember])
    def mine(request: Request) -> Response:
        return _mine(request)


class TransactionController:
    @_list_schema(
        "payments_transactions_list", TRANSACTION_SORT, TRANSACTION_FILTER, "GatewayTransaction",
        schema.TransactionData,
    )
    @api_view(["GET"])
    @permission_classes([CanView])
    def collection(request: Request) -> Response:
        return _transactions(request)

    @extend_schema(responses=TransactionResponse, tags=TAGS)
    @api_view(["GET"])
    @permission_classes([CanView])
    def detail(request: Request, transaction_id: int) -> Response:
        return TransactionView().get_extract(request.scope, transaction_id)

    @extend_schema(responses={(200, "application/pdf"): OpenApiTypes.BINARY}, tags=TAGS)
    @api_view(["GET"])
    @permission_classes([IsMember])
    def receipt(request: Request, transaction_id: int) -> HttpResponse:
        return TransactionView().receipt_extract(request.scope, request.user, transaction_id)

    @_write_schema("POST", None, TransactionResponse)
    @api_view(["POST"])
    @permission_classes([CanReconcile])
    def reconcile(request: Request, transaction_id: int) -> Response:
        return TransactionView().reconcile_extract(request.scope, transaction_id)


class RefundController:
    @_list_schema("payments_refunds_list", REFUND_SORT, REFUND_FILTER, "Refund", schema.RefundData)
    @_write_schema("POST", RefundSerializer, RefundResponse, 201, parameters=[KEY_HEADER])
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanView, POST=CanRefund)])
    def collection(request: Request) -> Response:
        return _refund(request) if request.method == "POST" else _refunds(request)

    @extend_schema(responses=RefundResponse, tags=TAGS)
    @api_view(["GET"])
    @permission_classes([CanView])
    def detail(request: Request, refund_id: int) -> Response:
        return RefundView().get_extract(request.scope, refund_id)


class ReconciliationController:
    @_list_schema(
        "finance_reconciliation_list", TRANSACTION_SORT, TRANSACTION_FILTER, "Reconciliation",
        schema.TransactionData,
    )
    @api_view(["GET"])
    @permission_classes([CanReconcile])
    def collection(request: Request) -> Response:
        return _transactions(request)

    @_write_schema("POST", ReconcileRunSerializer, envelope("ReconciliationRun", schema.ReconcileData()))
    @api_view(["POST"])
    @permission_classes([CanReconcile])
    def run(request: Request) -> Response:
        return _run(request)


class WebhookController:
    @extend_schema(request=OpenApiTypes.OBJECT, responses=envelope("Webhook"), tags=TAGS)
    @api_view(["POST"])
    @authentication_classes([])
    @permission_classes([AllowAny])
    @throttle_classes([WebhookThrottle])
    def razorpay(request: Request, webhook_ref: str) -> Response:
        return WebhookView().receive_extract(request, webhook_ref)
