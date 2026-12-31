from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly.constants import Roles
from smly_apps.access.permission_registry import Perm
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import IsMember, by_method, has_permission, has_role
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.work_orders.serializers.request import orders as request_of
from smly_apps.work_orders.serializers.response import schema
from smly_apps.work_orders.views.orders import WorkOrderView

TAGS = ["work-orders"]
CanView = has_permission(Perm.work_view, Perm.work_manage, Perm.work_approve)
CanManage = has_permission(Perm.work_manage)
CanApprove = has_permission(Perm.work_approve)
IsWorker = has_role(Roles.staff, Roles.guard, Roles.service_provider)

SORT = {"createdAt": "created_at", "number": "number", "dueDate": "due_date"}
FILTERS = {
    "societyId": "society_id__exact", "status": "status__iexact", "complaintId": "complaint_id__exact",
    "overdue": "overdue__exact",
}
OrderList = get_all_serializer("WorkOrderListSerializer", SORT, FILTERS)
PageList = get_all_serializer("WorkOrderPageSerializer")

OrderResponse = envelope("WorkOrder", schema.WorkOrderData())
OrderListResponse = envelope("WorkOrderList", page_of("WorkOrder", schema.WorkOrderData))


def _list_schema(operation_id: str, response, sort: dict = SORT, filters: dict = FILTERS):
    return extend_schema(
        methods=["GET"], operation_id=operation_id,
        parameters=SwaggerPage.get_all_parameters(tuple(sort), tuple(filters)), responses=response, tags=TAGS,
    )


def _write(request, response, status_code: int = 200, method: str = "POST"):
    return extend_schema(
        methods=[method], request=request,
        responses=SwaggerPage.response(response=response, status_code=status_code), tags=TAGS,
    )


@SerializerValidations(serializer=OrderList).validate
def _all(request: Request) -> Response:
    return WorkOrderView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=OrderList).validate
def _mine(request: Request) -> Response:
    return WorkOrderView().get_all_extract(request.params, request.scope, request.user, mine=True)


@SerializerValidations(serializer=request_of.CreateWorkOrderSerializer).validate
def _create(request: Request) -> Response:
    key = request.headers.get("Idempotency-Key", "")
    return WorkOrderView().create_extract(request.params, key, request.scope, request.user)


@SerializerValidations(serializer=request_of.UpdateWorkOrderSerializer).validate
def _update(request: Request, order_id: int) -> Response:
    return WorkOrderView().update_extract(request.params.changes, request.scope, request.user, order_id)


@SerializerValidations(serializer=PageList).validate
def _history(request: Request, order_id: int) -> Response:
    return WorkOrderView().history_extract(request.params, request.scope, request.user, order_id)


@SerializerValidations(serializer=PageList).validate
def _expenses(request: Request, order_id: int) -> Response:
    return WorkOrderView().expenses_extract(request.params, request.scope, order_id)


@SerializerValidations(serializer=request_of.WorkOrderExpenseSerializer).validate
def _add_expense(request: Request, order_id: int) -> Response:
    key = request.headers.get("Idempotency-Key", "")
    return WorkOrderView().add_expense_extract(request.params, key, request.scope, request.user, order_id)


def _action(serializer: type, name: str, permission: type):
    """One POST that validates its body and calls `WorkOrderView.<name>_extract`."""

    @SerializerValidations(serializer=serializer).validate
    def call(request: Request, order_id: int) -> Response:
        method = getattr(WorkOrderView(), f"{name}_extract")
        return method(request.params, request.scope, request.user, order_id)

    @api_view(["POST"])
    @permission_classes([permission])
    def view(request: Request, order_id: int) -> Response:
        return call(request, order_id=order_id)

    return _write(serializer, OrderResponse)(view)


class WorkOrderController:
    @_list_schema("work_orders_list", OrderListResponse)
    @_write(request_of.CreateWorkOrderSerializer, OrderResponse, 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanView, POST=CanManage)])
    def collection(request: Request) -> Response:
        return _create(request) if request.method == "POST" else _all(request)

    @_list_schema("work_orders_my_assignments", OrderListResponse)
    @api_view(["GET"])
    @permission_classes([IsWorker])
    def my_assignments(request: Request) -> Response:
        return _mine(request)

    @extend_schema(methods=["GET"], responses=OrderResponse, tags=TAGS)
    @_write(request_of.UpdateWorkOrderSerializer, OrderResponse, method="PATCH")
    @extend_schema(
        methods=["DELETE"], responses=OrderResponse, tags=TAGS,
        parameters=[OpenApiParameter("reason", str, description="Needed once work has started")],
    )
    @api_view(["GET", "PATCH", "DELETE"])
    @permission_classes([by_method(GET=IsMember, PATCH=CanManage, DELETE=CanManage)])
    def detail(request: Request, order_id: int) -> Response:
        if request.method == "PATCH":
            return _update(request, order_id=order_id)
        if request.method == "DELETE":
            reason = request.query_params.get("reason", "").strip()
            return WorkOrderView().cancel_extract(request.scope, request.user, order_id, reason)
        return WorkOrderView().get_extract(request.scope, request.user, order_id)

    @_list_schema(
        "work_orders_history",
        envelope("WorkOrderEventList", page_of("WorkOrderEvent", schema.WorkOrderEventData)), {}, {},
    )
    @api_view(["GET"])
    @permission_classes([IsMember])
    def history(request: Request, order_id: int) -> Response:
        return _history(request, order_id=order_id)

    @_list_schema(
        "work_orders_expenses",
        envelope("WorkOrderExpenseList", page_of("WorkOrderExpense", schema.WorkOrderExpenseData)), {}, {},
    )
    @_write(request_of.WorkOrderExpenseSerializer, envelope("WorkOrderExpenseAdded"), 201)
    @api_view(["GET", "POST"])
    @permission_classes([by_method(GET=CanView, POST=CanManage)])
    def expenses(request: Request, order_id: int) -> Response:
        if request.method == "POST":
            return _add_expense(request, order_id=order_id)
        return _expenses(request, order_id=order_id)

    @_write(None, OrderResponse)
    @api_view(["POST"])
    @permission_classes([CanApprove])
    def approve(request: Request, order_id: int) -> Response:
        return WorkOrderView().approve_extract(request.scope, request.user, order_id)

    reject = _action(request_of.WorkOrderReasonSerializer, "reject", CanApprove)
    assign = _action(request_of.AssignWorkOrderSerializer, "assign", CanManage)
    start = _action(request_of.WorkOrderNoteSerializer, "start", IsMember)
    complete = _action(request_of.WorkOrderNoteSerializer, "complete", IsMember)
    confirm = _action(request_of.WorkOrderNoteSerializer, "confirm", CanManage)
    send_back = _action(request_of.WorkOrderReasonSerializer, "send_back", CanManage)
