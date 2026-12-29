from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.finance.serializers.request.finance import (
    CreateFundSerializer,
    OpeningBalanceSerializer,
    ReverseSerializer,
    TransferSerializer,
    UpdateFundSerializer,
)
from smly_apps.finance.serializers.response.schema import EntryData, FundData, TransferData
from smly_apps.finance.views.fund import FundView
from smly_apps.finance.views.ledger import LedgerView
from smly_apps.finance.views.transfer import TransferView

TAGS = ["finance"]
CanView = has_permission(Perm.finance_view)
CanManage = has_permission(Perm.finance_manage)
CanTransfer = has_permission(Perm.finance_transfer)

FUND_SORT = {"name": "name", "balance": "balance", "createdAt": "created_at"}
FUND_FILTER = {"societyId": "society_id__exact", "fundType": "fund_type", "isActive": "is_active__exact"}
ENTRY_SORT = {"entryDate": "entry_date", "createdAt": "created_at"}
ENTRY_FILTER = {"societyId": "society_id__exact", "fundId": "fund_id__exact", "entryType": "entry_type"}
FundList = get_all_serializer("FundListSerializer", FUND_SORT, FUND_FILTER)
EntryList = get_all_serializer("EntryListSerializer", ENTRY_SORT, ENTRY_FILTER)
FundResponse = envelope("Fund", FundData())
EntryResponse = envelope("LedgerEntry", EntryData())
EntryPage = page_of("LedgerEntry", EntryData)


def _list_schema(operation_id: str, sort: dict, filters: dict, response):
    return extend_schema(
        methods=["GET"],
        operation_id=operation_id,
        parameters=SwaggerPage.get_all_parameters(tuple(sort), tuple(filters)),
        responses=response,
        tags=TAGS,
    )


def _post_schema(request: type, response, **kwargs):
    return extend_schema(
        methods=["POST"], request=request,
        responses=SwaggerPage.response(response=response, status_code=201), tags=TAGS, **kwargs,
    )


@SerializerValidations(serializer=FundList).validate
def _funds(request: Request) -> Response:
    return FundView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=CreateFundSerializer).validate
def _create_fund(request: Request) -> Response:
    return FundView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=UpdateFundSerializer).validate
def _update_fund(request: Request, fund_id: int) -> Response:
    return FundView().update_extract(request.params.changes, request.scope, request.user, fund_id)


@SerializerValidations(serializer=OpeningBalanceSerializer).validate
def _opening(request: Request, fund_id: int) -> Response:
    return FundView().opening_extract(request.params, request.scope, request.user, fund_id)


@SerializerValidations(serializer=EntryList).validate
def _entries(request: Request, fund_id: int | None = None) -> Response:
    return LedgerView().get_all_extract(request.params, request.scope, fund_id)


@SerializerValidations(serializer=TransferSerializer).validate
def _transfer(request: Request) -> Response:
    key = request.headers.get("Idempotency-Key", "")
    return TransferView().create_extract(request.params, key, request.scope, request.user)


@SerializerValidations(serializer=ReverseSerializer).validate
def _reverse(request: Request, entry_id: int) -> Response:
    return LedgerView().reverse_extract(request.params, request.scope, request.user, entry_id)


class FundController:
    @_list_schema("finance_funds_list", FUND_SORT, FUND_FILTER, envelope("Funds", page_of("Fund", FundData)))
    @_post_schema(CreateFundSerializer, FundResponse)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanView, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create_fund(request) if request.method == "POST" else _funds(request)

    @extend_schema(methods=["GET"], responses=FundResponse, tags=TAGS)
    @extend_schema(methods=["PATCH"], request=UpdateFundSerializer, responses=FundResponse, tags=TAGS)
    @api_view(["GET", "PATCH"])
    @permission_classes([by_method(GET=CanView, PATCH=CanManage)])
    def detail(request: Request, fund_id: int) -> Response:
        if request.method == "PATCH":
            return _update_fund(request, fund_id=fund_id)
        return FundView().get_extract(request.scope, fund_id)

    @_list_schema("finance_fund_transactions", ENTRY_SORT, ENTRY_FILTER, envelope("FundTransactions", EntryPage))
    @api_view(["GET"])
    @permission_classes([CanView])
    def transactions(request: Request, fund_id: int) -> Response:
        return _entries(request, fund_id=fund_id)

    @_post_schema(OpeningBalanceSerializer, EntryResponse)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def opening_balance(request: Request, fund_id: int) -> Response:
        return _opening(request, fund_id=fund_id)


class LedgerController:
    @_list_schema("finance_ledger_list", ENTRY_SORT, ENTRY_FILTER, envelope("Ledger", EntryPage))
    @api_view(["GET"])
    @permission_classes([CanView])
    def collection(request: Request) -> Response:
        return _entries(request)

    @extend_schema(responses=EntryResponse, tags=TAGS)
    @api_view(["GET"])
    @permission_classes([CanView])
    def detail(request: Request, entry_id: int) -> Response:
        return LedgerView().get_extract(request.scope, entry_id)

    @_post_schema(ReverseSerializer, envelope("Reversal", serializers.ListField(child=EntryData())))
    @api_view(["POST"])
    @permission_classes([CanTransfer])
    def reverse(request: Request, entry_id: int) -> Response:
        return _reverse(request, entry_id=entry_id)

    @_post_schema(
        TransferSerializer,
        envelope("FundTransfer", TransferData()),
        parameters=[OpenApiParameter("Idempotency-Key", OpenApiTypes.STR, OpenApiParameter.HEADER, required=True)],
    )
    @api_view(["POST"])
    @permission_classes([CanTransfer])
    def transfer(request: Request) -> Response:
        return _transfer(request)
