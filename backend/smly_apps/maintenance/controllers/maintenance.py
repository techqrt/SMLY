from django.http import HttpResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import IsMember, by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.maintenance.access import CanViewOwnBills, resident_bills
from smly_apps.maintenance.models import Bill
from smly_apps.maintenance.serializers.request.maintenance import (
    AdjustmentSerializer,
    CancelMonthSerializer,
    CreateBillSerializer,
    CreateCategorySerializer,
    CreatePlanSerializer,
    GenerateSerializer,
    PaymentSerializer,
    ReasonSerializer,
    ReversePaymentSerializer,
    SocietySerializer,
    SummarySerializer,
    UpdateBillSerializer,
    UpdateCategorySerializer,
    UpdatePlanSerializer,
)
from smly_apps.maintenance.serializers.response import schema
from smly_apps.maintenance.views.bill import BillView
from smly_apps.maintenance.views.payment import PaymentView
from smly_apps.maintenance.views.plan import CategoryView, PlanView
from smly_apps.maintenance.views.summary import SummaryView

TAGS = ["maintenance"]
CanView = has_permission(Perm.maintenance_view)
CanManage = has_permission(Perm.maintenance_manage)
CanCollect = has_permission(Perm.maintenance_collect)
CanAdjust = has_permission(Perm.maintenance_adjust)


def _list(name: str, sort: dict, filters: dict) -> tuple:
    filters = {"societyId": "society_id__exact", **filters}
    return get_all_serializer(name, sort, filters), sort, filters


CategoryList = _list("CategoryListSerializer", {"name": "name"}, {"isActive": "is_active__exact"})
PlanList = _list("PlanListSerializer", {"name": "name"}, {"isActive": "is_active__exact", "fundId": "fund_id__exact"})
BillList = _list(
    "BillListSerializer",
    {"number": "number", "period": "period", "dueDate": "due_date"},
    {"flatId": "flat_id__exact", "planId": "plan_id__exact", "status": "status__iexact"},
)
PaymentList = _list(
    "PaymentListSerializer",
    {"paidOn": "paid_on", "amount": "amount"},
    {"billId": "bill_id__exact", "flatId": "bill__flat_id__exact", "method": "method"},
)
PenaltyList = _list("PenaltyListSerializer", {"appliedOn": "applied_on"}, {"billId": "bill_id__exact"})
AdjustmentList = _list(
    "AdjustmentListSerializer", {"createdAt": "created_at"}, {"billId": "bill_id__exact", "kind": "kind"}
)

CategoryResponse = envelope("ChargeCategory", schema.CategoryData())
PlanResponse = envelope("MaintenancePlan", schema.PlanData())
BillResponse = envelope("Bill", schema.BillDetailData())
PaymentResponse = envelope("BillPayment", schema.PaymentData())
BillPage = page_of("Bill", schema.BillData)
KEY_HEADER = OpenApiParameter("Idempotency-Key", OpenApiTypes.STR, OpenApiParameter.HEADER, required=True)
PDF = {(200, "application/pdf"): OpenApiTypes.BINARY}


def _list_schema(operation_id: str, listing: tuple, name: str, item: type):
    return extend_schema(
        methods=["GET"],
        operation_id=operation_id,
        parameters=SwaggerPage.get_all_parameters(tuple(listing[1]), tuple(listing[2])),
        responses=envelope(f"{name}List", page_of(name, item)),
        tags=TAGS,
    )


def _write_schema(method: str, request, response, status_code: int = 200, **kwargs):
    return extend_schema(
        methods=[method], request=request,
        responses=SwaggerPage.response(response=response, status_code=status_code), tags=TAGS, **kwargs,
    )


def _summary_schema(operation_id: str):
    return extend_schema(
        operation_id=operation_id,
        parameters=[SummarySerializer],
        responses=envelope(operation_id.title().replace("_", ""), schema.MoneySummaryData()),
        tags=TAGS,
    )


@SerializerValidations(serializer=CategoryList[0]).validate
def _categories(request: Request) -> Response:
    return CategoryView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=CreateCategorySerializer).validate
def _create_category(request: Request) -> Response:
    return CategoryView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=UpdateCategorySerializer).validate
def _update_category(request: Request, category_id: int) -> Response:
    return CategoryView().update_extract(request.params.changes, request.scope, request.user, category_id)


@SerializerValidations(serializer=PlanList[0]).validate
def _plans(request: Request) -> Response:
    return PlanView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=CreatePlanSerializer).validate
def _create_plan(request: Request) -> Response:
    return PlanView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=UpdatePlanSerializer).validate
def _update_plan(request: Request, plan_id: int) -> Response:
    return PlanView().update_extract(request.params.changes, request.scope, request.user, plan_id)


@SerializerValidations(serializer=BillList[0]).validate
def _bills(request: Request) -> Response:
    return BillView().get_all_extract(request.params, Bill.objects.for_scope(request.scope))


@SerializerValidations(serializer=BillList[0]).validate
def _my_bills(request: Request) -> Response:
    return BillView().get_all_extract(request.params, resident_bills(request.scope, request.user))


@SerializerValidations(serializer=CreateBillSerializer).validate
def _create_bill(request: Request) -> Response:
    key = request.headers.get("Idempotency-Key", "")
    return BillView().create_extract(request.params, key, request.scope, request.user)


@SerializerValidations(serializer=CancelMonthSerializer).validate
def _cancel_month(request: Request) -> Response:
    return BillView().cancel_month_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=UpdateBillSerializer).validate
def _update_bill(request: Request, bill_id: int) -> Response:
    return BillView().update_extract(request.params.changes, request.scope, request.user, bill_id)


@SerializerValidations(serializer=ReasonSerializer).validate
def _cancel(request: Request, bill_id: int) -> Response:
    return BillView().cancel_extract(request.params, request.scope, request.user, bill_id)


@SerializerValidations(serializer=GenerateSerializer).validate
def _generate(request: Request) -> Response:
    return BillView().generate_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=SocietySerializer).validate
def _calculate(request: Request) -> Response:
    return BillView().calculate_extract(request.params.society_id, request.scope)


@SerializerValidations(serializer=PenaltyList[0]).validate
def _penalties(request: Request) -> Response:
    return BillView().penalties_extract(request.params, request.scope)


@SerializerValidations(serializer=AdjustmentList[0]).validate
def _adjustments(request: Request) -> Response:
    return BillView().adjustments_extract(request.params, request.scope)


@SerializerValidations(serializer=AdjustmentSerializer).validate
def _adjust(request: Request) -> Response:
    return BillView().adjust_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=PaymentList[0]).validate
def _payments(request: Request) -> Response:
    return PaymentView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=PaymentSerializer).validate
def _pay(request: Request, bill_id: int) -> Response:
    key = request.headers.get("Idempotency-Key", "")
    return PaymentView().create_extract(request.params, key, request.scope, request.user, bill_id)


@SerializerValidations(serializer=ReversePaymentSerializer).validate
def _reverse(request: Request, payment_id: int) -> Response:
    return PaymentView().reverse_extract(request.params, request.scope, request.user, payment_id)


@SerializerValidations(serializer=SummarySerializer).validate
def _collection_summary(request: Request) -> Response:
    return SummaryView().collection_extract(request.params, request.scope)


@SerializerValidations(serializer=SummarySerializer).validate
def _pending_summary(request: Request) -> Response:
    return SummaryView().pending_extract(request.params, request.scope)


@SerializerValidations(serializer=SummarySerializer).validate
def _monthly_summary(request: Request) -> Response:
    return SummaryView().monthly_extract(request.params, request.scope)


class CategoryController:
    @_list_schema("maintenance_categories_list", CategoryList, "ChargeCategory", schema.CategoryData)
    @_write_schema("POST", CreateCategorySerializer, CategoryResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanView, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create_category(request) if request.method == "POST" else _categories(request)

    @_write_schema("PATCH", UpdateCategorySerializer, CategoryResponse)
    @extend_schema(methods=["DELETE"], responses=CategoryResponse, tags=TAGS)
    @api_view(["PATCH", "DELETE"])
    @permission_classes([CanManage])
    def detail(request: Request, category_id: int) -> Response:
        if request.method == "DELETE":
            return CategoryView().update_extract({"is_active": False}, request.scope, request.user, category_id)
        return _update_category(request, category_id=category_id)


class PlanController:
    @_list_schema("maintenance_plans_list", PlanList, "MaintenancePlan", schema.PlanData)
    @_write_schema("POST", CreatePlanSerializer, PlanResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanView, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create_plan(request) if request.method == "POST" else _plans(request)

    @extend_schema(methods=["GET"], responses=PlanResponse, tags=TAGS)
    @_write_schema("PATCH", UpdatePlanSerializer, PlanResponse)
    @extend_schema(methods=["DELETE"], responses=PlanResponse, tags=TAGS)
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([by_method(GET=CanView, PATCH=CanManage, DELETE=CanManage)])
    def detail(request: Request, plan_id: int) -> Response:
        if request.method == "PATCH":
            return _update_plan(request, plan_id=plan_id)
        if request.method == "DELETE":
            return PlanView().update_extract({"is_active": False}, request.scope, request.user, plan_id)
        return PlanView().get_extract(request.scope, plan_id)


class BillController:
    @_list_schema("maintenance_bills_list", BillList, "Bill", schema.BillData)
    @_write_schema("POST", CreateBillSerializer, BillResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanView, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create_bill(request) if request.method == "POST" else _bills(request)

    @extend_schema(methods=["GET"], responses=BillResponse, tags=TAGS)
    @_write_schema("PATCH", UpdateBillSerializer, BillResponse)
    @api_view(["GET", "PATCH"])
    @permission_classes([by_method(GET=CanView, PATCH=CanManage)])
    def detail(request: Request, bill_id: int) -> Response:
        if request.method == "PATCH":
            return _update_bill(request, bill_id=bill_id)
        return BillView().get_extract(request.scope, bill_id)

    @_write_schema("POST", GenerateSerializer, envelope("Generation", schema.GenerationData()), 201)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def generate_monthly(request: Request) -> Response:
        return _generate(request)

    @_write_schema("POST", ReasonSerializer, BillResponse)
    @api_view(["POST"])
    @permission_classes([CanAdjust])
    def cancel(request: Request, bill_id: int) -> Response:
        return _cancel(request, bill_id=bill_id)

    @_write_schema("POST", CancelMonthSerializer, envelope("CancelMonth", schema.CancelMonthData()))
    @api_view(["POST"])
    @permission_classes([CanAdjust])
    def cancel_month(request: Request) -> Response:
        return _cancel_month(request)

    @extend_schema(responses=PDF, tags=TAGS)
    @api_view(["GET"])
    @permission_classes([IsMember])
    def receipt(request: Request, bill_id: int) -> HttpResponse:
        return BillView().receipt_extract(request.scope, request.user, Perm.maintenance_view, bill_id)

    @_list_schema("maintenance_my_bills", BillList, "MyBill", schema.BillData)
    @api_view(["GET"])
    @permission_classes([CanViewOwnBills])
    def mine(request: Request) -> Response:
        return _my_bills(request)

    @extend_schema(responses=envelope("MyDues", schema.MyDuesData()), tags=TAGS)
    @api_view(["GET"])
    @permission_classes([CanViewOwnBills])
    def my_dues(request: Request) -> Response:
        return BillView().my_dues_extract(request.scope, request.user)

    @_list_schema("maintenance_penalties_list", PenaltyList, "Penalty", schema.PenaltyData)
    @api_view(["GET"])
    @permission_classes([CanView])
    def penalties(request: Request) -> Response:
        return _penalties(request)

    @_write_schema("POST", SocietySerializer, envelope("PenaltyRun", schema.PenaltyRunData()))
    @api_view(["POST"])
    @permission_classes([CanManage])
    def calculate_penalties(request: Request) -> Response:
        return _calculate(request)

    @_list_schema("maintenance_adjustments_list", AdjustmentList, "Adjustment", schema.AdjustmentData)
    @_write_schema("POST", AdjustmentSerializer, BillResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanView, POST=CanAdjust)])
    def adjustments(request: Request) -> Response:
        return _adjust(request) if request.method == "POST" else _adjustments(request)


class PaymentController:
    @_list_schema("maintenance_payments_list", PaymentList, "BillPayment", schema.PaymentData)
    @api_view(["GET"])
    @permission_classes([CanView])
    def collection(request: Request) -> Response:
        return _payments(request)

    @extend_schema(responses=PaymentResponse, tags=TAGS)
    @api_view(["GET"])
    @permission_classes([CanView])
    def detail(request: Request, payment_id: int) -> Response:
        return PaymentView().get_extract(request.scope, payment_id)

    @_write_schema("POST", PaymentSerializer, PaymentResponse, 201, parameters=[KEY_HEADER])
    @api_view(["POST"])
    @permission_classes([CanCollect])
    def create(request: Request, bill_id: int) -> Response:
        return _pay(request, bill_id=bill_id)

    @_write_schema("POST", ReversePaymentSerializer, PaymentResponse, 201)
    @api_view(["POST"])
    @permission_classes([CanCollect])
    def reverse(request: Request, payment_id: int) -> Response:
        return _reverse(request, payment_id=payment_id)

    @extend_schema(responses=PDF, tags=TAGS)
    @api_view(["GET"])
    @permission_classes([IsMember])
    def receipt(request: Request, payment_id: int) -> HttpResponse:
        return PaymentView().receipt_extract(request.scope, request.user, Perm.maintenance_view, payment_id)


class SummaryController:
    @_summary_schema("maintenance_collection_summary")
    @api_view(["GET"])
    @permission_classes([CanView])
    def collection(request: Request) -> Response:
        return _collection_summary(request)

    @_summary_schema("maintenance_pending_summary")
    @api_view(["GET"])
    @permission_classes([CanView])
    def pending(request: Request) -> Response:
        return _pending_summary(request)

    @_summary_schema("maintenance_monthly_summary")
    @api_view(["GET"])
    @permission_classes([CanView])
    def monthly(request: Request) -> Response:
        return _monthly_summary(request)
