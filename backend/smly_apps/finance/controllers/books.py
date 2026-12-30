from django.http import FileResponse
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    parser_classes,
    permission_classes,
)
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.access.permission_registry import Perm
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import by_method, has_permission
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.finance.access import CanSeeFinance
from smly_apps.finance.serializers.request.books import (
    AttachmentSerializer,
    CreateExpenseCategorySerializer,
    CreateExpenseSerializer,
    CreateIncomeSerializer,
    FinanceReasonSerializer,
    ReportSerializer,
    UpdateExpenseCategorySerializer,
    UpdateExpenseSerializer,
    UpdateIncomeSerializer,
)
from smly_apps.finance.serializers.response import books as schema
from smly_apps.finance.views.attachment import AttachmentView
from smly_apps.finance.views.expense import ExpenseCategoryView, ExpenseView
from smly_apps.finance.views.income import IncomeView
from smly_apps.finance.views.reports import ReportView

TAGS = ["finance"]
CanView = has_permission(Perm.finance_view)
CanManage = has_permission(Perm.finance_manage)
CanCreate = has_permission(Perm.expense_create)
CanApprove = has_permission(Perm.expense_approve)
CanCancel = has_permission(Perm.expense_create, Perm.expense_approve)


def _list(name: str, sort: dict, filters: dict) -> tuple:
    filters = {"societyId": "society_id__exact", **filters}
    return get_all_serializer(name, sort, filters), sort, filters


IncomeList = _list("IncomeListSerializer", {"receivedOn": "received_on", "amount": "amount"},
                   {"fundId": "fund_id__exact", "method": "method__iexact"})
CategoryList = _list("ExpenseCategoryListSerializer", {"name": "name"}, {"isActive": "is_active__exact"})
ExpenseList = _list("ExpenseListSerializer", {"expenseDate": "expense_date", "amount": "amount"},
                    {"categoryId": "category_id__exact", "fundId": "fund_id__exact", "status": "status__iexact"})

IncomeResponse = envelope("Income", schema.IncomeData())
CategoryResponse = envelope("ExpenseCategory", schema.ExpenseCategoryData())
ExpenseResponse = envelope("Expense", schema.ExpenseData())
ReportResponse = envelope("Report", schema.ReportData())
KEY_HEADER = OpenApiParameter("Idempotency-Key", OpenApiTypes.STR, OpenApiParameter.HEADER, required=True)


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


def _report_schema(operation_id: str):
    return extend_schema(
        operation_id=operation_id, parameters=[ReportSerializer], responses=ReportResponse, tags=TAGS
    )


@SerializerValidations(serializer=IncomeList[0]).validate
def _incomes(request: Request) -> Response:
    return IncomeView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=CreateIncomeSerializer).validate
def _create_income(request: Request) -> Response:
    key = request.headers.get("Idempotency-Key", "")
    return IncomeView().create_extract(request.params, key, request.scope, request.user)


@SerializerValidations(serializer=UpdateIncomeSerializer).validate
def _update_income(request: Request, income_id: int) -> Response:
    return IncomeView().update_extract(request.params.changes, request.scope, request.user, income_id)


@SerializerValidations(serializer=FinanceReasonSerializer).validate
def _cancel_income(request: Request, income_id: int) -> Response:
    return IncomeView().cancel_extract(request.params, request.scope, request.user, income_id)


@SerializerValidations(serializer=CategoryList[0]).validate
def _categories(request: Request) -> Response:
    return ExpenseCategoryView().get_all_extract(request.params, request.scope)


@SerializerValidations(serializer=CreateExpenseCategorySerializer).validate
def _create_category(request: Request) -> Response:
    return ExpenseCategoryView().create_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=UpdateExpenseCategorySerializer).validate
def _update_category(request: Request, category_id: int) -> Response:
    return ExpenseCategoryView().update_extract(request.params.changes, request.scope, request.user, category_id)


@SerializerValidations(serializer=ExpenseList[0]).validate
def _expenses(request: Request) -> Response:
    return ExpenseView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=CreateExpenseSerializer).validate
def _create_expense(request: Request) -> Response:
    key = request.headers.get("Idempotency-Key", "")
    return ExpenseView().create_extract(request.params, key, request.scope, request.user)


@SerializerValidations(serializer=UpdateExpenseSerializer).validate
def _update_expense(request: Request, expense_id: int) -> Response:
    return ExpenseView().update_extract(request.params.changes, request.scope, request.user, expense_id)


@SerializerValidations(serializer=FinanceReasonSerializer).validate
def _reject(request: Request, expense_id: int) -> Response:
    return ExpenseView().reject_extract(request.params, request.scope, request.user, expense_id)


@SerializerValidations(serializer=AttachmentSerializer).validate
def _attach(request: Request, expense_id: int) -> Response:
    return AttachmentView().add_extract(request.params.file, request.scope, request.user, expense_id)


@SerializerValidations(serializer=ReportSerializer).validate
def _dashboard(request: Request) -> Response:
    return ReportView().dashboard_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=ReportSerializer).validate
def _cash_flow(request: Request) -> Response:
    return ReportView().cash_flow_extract(request.params, request.scope)


@SerializerValidations(serializer=ReportSerializer).validate
def _balance_sheet(request: Request) -> Response:
    return ReportView().balance_sheet_extract(request.params, request.scope)


class IncomeController:
    @_list_schema("finance_income_list", IncomeList, "Income", schema.IncomeData)
    @_write_schema("POST", CreateIncomeSerializer, IncomeResponse, 201, parameters=[KEY_HEADER])
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanView, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create_income(request) if request.method == "POST" else _incomes(request)

    @extend_schema(methods=["GET"], responses=IncomeResponse, tags=TAGS)
    @_write_schema("PATCH", UpdateIncomeSerializer, IncomeResponse)
    @api_view(["GET", "PATCH"])
    @permission_classes([by_method(GET=CanView, PATCH=CanManage)])
    def detail(request: Request, income_id: int) -> Response:
        if request.method == "PATCH":
            return _update_income(request, income_id=income_id)
        return IncomeView().get_extract(request.scope, income_id)

    @_write_schema("POST", FinanceReasonSerializer, IncomeResponse)
    @api_view(["POST"])
    @permission_classes([CanManage])
    def cancel(request: Request, income_id: int) -> Response:
        return _cancel_income(request, income_id=income_id)


class ExpenseCategoryController:
    @_list_schema("finance_expense_categories_list", CategoryList, "ExpenseCategory", schema.ExpenseCategoryData)
    @_write_schema("POST", CreateExpenseCategorySerializer, CategoryResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanView, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create_category(request) if request.method == "POST" else _categories(request)

    @_write_schema("PATCH", UpdateExpenseCategorySerializer, CategoryResponse)
    @extend_schema(methods=["DELETE"], responses=CategoryResponse, tags=TAGS)
    @api_view(["PATCH", "DELETE"])
    @permission_classes([CanManage])
    def detail(request: Request, category_id: int) -> Response:
        if request.method == "DELETE":
            return ExpenseCategoryView().update_extract(
                {"is_active": False}, request.scope, request.user, category_id
            )
        return _update_category(request, category_id=category_id)


class ExpenseController:
    @_list_schema("finance_expenses_list", ExpenseList, "Expense", schema.ExpenseData)
    @_write_schema("POST", CreateExpenseSerializer, ExpenseResponse, 201, parameters=[KEY_HEADER])
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanSeeFinance, POST=CanCreate)])
    def collection(request: Request) -> Response:
        return _create_expense(request) if request.method == "POST" else _expenses(request)

    @extend_schema(methods=["GET"], responses=ExpenseResponse, tags=TAGS)
    @_write_schema("PATCH", UpdateExpenseSerializer, ExpenseResponse)
    @extend_schema(methods=["DELETE"], responses=ExpenseResponse, tags=TAGS)
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([by_method(GET=CanSeeFinance, PATCH=CanCreate, DELETE=CanCancel)])
    def detail(request: Request, expense_id: int) -> Response:
        if request.method == "PATCH":
            return _update_expense(request, expense_id=expense_id)
        if request.method == "DELETE":
            return ExpenseView().cancel_extract(request.scope, request.user, expense_id)
        return ExpenseView().get_extract(request.scope, request.user, expense_id)

    @_write_schema("POST", None, ExpenseResponse)
    @api_view(["POST"])
    @permission_classes([CanCreate])
    def submit(request: Request, expense_id: int) -> Response:
        return ExpenseView().submit_extract(request.scope, request.user, expense_id)

    @_write_schema("POST", None, ExpenseResponse)
    @api_view(["POST"])
    @permission_classes([CanApprove])
    def approve(request: Request, expense_id: int) -> Response:
        return ExpenseView().approve_extract(request.scope, request.user, expense_id)

    @_write_schema("POST", FinanceReasonSerializer, ExpenseResponse)
    @api_view(["POST"])
    @permission_classes([CanApprove])
    def reject(request: Request, expense_id: int) -> Response:
        return _reject(request, expense_id=expense_id)


class AttachmentController:
    @extend_schema(
        request={"multipart/form-data": AttachmentSerializer},
        responses=SwaggerPage.response(
            response=envelope("ExpenseFile", schema.AttachmentData()), status_code=201
        ),
        tags=TAGS,
    )
    @api_view(["POST"])
    @parser_classes([MultiPartParser])
    @permission_classes([CanCreate])
    def add(request: Request, expense_id: int) -> Response:
        return _attach(request, expense_id=expense_id)

    @extend_schema(methods=["GET"], responses=envelope("ExpenseFileLink", schema.LinkData()), tags=TAGS)
    @extend_schema(methods=["DELETE"], responses=envelope("ExpenseFileRemoved"), tags=TAGS)
    @api_view(["GET", "DELETE"])
    @permission_classes([by_method(GET=CanSeeFinance, DELETE=CanCreate)])
    def detail(request: Request, expense_id: int, file_id: int) -> Response:
        if request.method == "DELETE":
            return AttachmentView().remove_extract(request.scope, request.user, expense_id, file_id)
        return AttachmentView().link_extract(request.scope, request.user, expense_id, file_id)

    @extend_schema(responses={(200, "application/octet-stream"): OpenApiTypes.BINARY}, tags=TAGS)
    @api_view(["GET"])
    @authentication_classes([])
    @permission_classes([AllowAny])
    def download(request: Request, token: str) -> FileResponse:
        """The signed token is the permission; access is checked again when it is used."""
        return AttachmentView().download_extract(token)


class ReportController:
    @_report_schema("finance_dashboard")
    @api_view(["GET"])
    @permission_classes([CanSeeFinance])
    def dashboard(request: Request) -> Response:
        return _dashboard(request)

    @_report_schema("finance_cash_flow")
    @api_view(["GET"])
    @permission_classes([CanView])
    def cash_flow(request: Request) -> Response:
        return _cash_flow(request)

    @_report_schema("finance_balance_sheet")
    @api_view(["GET"])
    @permission_classes([CanView])
    def balance_sheet(request: Request) -> Response:
        return _balance_sheet(request)
