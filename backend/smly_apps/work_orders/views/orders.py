"""Created, approved if over the limit, assigned, done, reviewed."""
from django.db import transaction
from django.db.models import Max
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError

from smly.constants import Constants
from smly_apps.access.holders import holders_of
from smly_apps.access.permission_registry import Perm
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope, build_scope
from smly_apps.complaints.access import admins_of
from smly_apps.complaints.models import Complaint
from smly_apps.complaints.views.common import announce as announce_complaint
from smly_apps.complaints.views.common import record as record_complaint
from smly_apps.finance.models import Expense
from smly_apps.finance.views.common import money_rows
from smly_apps.finance.views.expense import ExpenseView
from smly_apps.service_providers.models import ServiceProvider
from smly_apps.staff.models import Staff
from smly_apps.units.views.common import lock_society
from smly_apps.work_orders.access import assigned_to, managed_societies, viewed_societies
from smly_apps.work_orders.approval import resume, settle
from smly_apps.work_orders.models import WorkOrder, WorkOrderEvent, WorkOrderExpense
from smly_apps.work_orders.views.common import record, rows, tell, worker_of

Status = WorkOrder.Status
Stage = Complaint.Status
# Budget and details can change until the work is finished.
EDITABLE = (
    Status.PENDING_APPROVAL, Status.APPROVED, Status.ASSIGNED, Status.IN_PROGRESS, Status.REJECTED,
)
ASSIGNABLE = (Status.APPROVED, Status.ASSIGNED, Status.IN_PROGRESS)
SPENDABLE = (Status.APPROVED, Status.ASSIGNED, Status.IN_PROGRESS, Status.IN_REVIEW, Status.COMPLETED)
EVENT_COLUMNS = {"action": "action", "note": "note", "created_at": "createdAt", "by__name": "by"}
EXPENSE_COLUMNS = {
    "expense_id": "expenseId",
    "expense__number": "number",
    "expense__amount": "amount",
    "expense__description": "description",
    "expense__expense_date": "expenseDate",
    "expense__status": "status",
}


class WorkOrderView:
    data_get = "Data fetched successfully"
    data_create = "Work order created"
    data_update = "Work order updated successfully"
    data_cancel = "Work order cancelled"
    data_assign = "Work order assigned"
    data_approve = "Work order approved"
    data_reject = "Work order rejected"
    data_start = "Work started"
    data_complete = "Work finished"
    data_confirm = "Completion confirmed"
    data_send_back = "Sent back for more work"
    data_expense = "Draft expense created"

    def get_all_extract(self, params: GetAll, scope: TenantScope, user, mine: bool = False):
        own = WorkOrder.objects.filter(assigned_to(scope, user))
        queryset = own if mine else WorkOrder.objects.filter(society_id__in=viewed_societies(scope))
        queryset = apply_list_params(
            queryset.order_by("-created_at", "-pk"), params, search_fields=("title", "description", "place")
        )
        ids, meta = paginate(queryset.values_list("pk", flat=True), params)
        return success_response(self.data_get, {"data": rows(ids, scope, params.values), **meta})

    def get_extract(self, scope: TenantScope, user, order_id: int):
        self._seen(scope, user, order_id)
        return success_response(self.data_get, rows([order_id], scope)[0])

    def history_extract(self, params: GetAll, scope: TenantScope, user, order_id: int):
        order = self._seen(scope, user, order_id)
        queryset = WorkOrderEvent.objects.filter(work_order=order).order_by("pk")
        found, meta = paginate(queryset.values(*EVENT_COLUMNS), params)
        data = map_rows(found, EVENT_COLUMNS, params.values)
        return success_response(self.data_get, {"data": data, **meta})

    def create_extract(self, params, scope: TenantScope, actor):
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            complaint = None
            if params.complaint_id:
                complaint = Complaint.objects.filter(pk=params.complaint_id, society=society).first()
                if complaint is None:
                    raise Http404
                if complaint.status in (Stage.COMPLETED, Stage.REJECTED, Stage.CANCELLED):
                    raise Conflict(Constants.work_complaint_closed)
            number = (WorkOrder.objects.filter(society=society).aggregate(last=Max("number"))["last"] or 0) + 1
            order = WorkOrder(
                society=society, number=number, created_by=actor, complaint=complaint, title=params.title,
                description=params.description, place=params.place, budget=params.budget,
                start_date=params.start_date, due_date=params.due_date,
            )
            settle(order)
            order.save()
            record(order, "created", actor)
            self._ask_approval(order, actor)
        return self._answer(self.data_create, order, scope, status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, order_id: int):
        with transaction.atomic():
            order = self._managed(scope, order_id)
            if order.status not in EDITABLE:
                raise Conflict(Constants.work_wrong_state)
            new_budget = changes.get("budget", order.budget) != order.budget
            for name, value in changes.items():
                setattr(order, name, value)
            if order.start_date and order.due_date and order.due_date < order.start_date:
                raise ValidationError({"due_date": "This is before the start date"})
            was = order.status
            # Editing a rejected order puts it forward again.
            if new_budget or was == Status.REJECTED:
                settle(order)
            order.save()
            record(order, "changed", actor)
            if order.status == Status.PENDING_APPROVAL and was != order.status:
                self._ask_approval(order, actor)
        return self._answer(self.data_update, order, scope)

    def cancel_extract(self, scope: TenantScope, actor, order_id: int):
        with transaction.atomic():
            order = self._managed(scope, order_id)
            if order.status in (Status.COMPLETED, Status.CANCELLED):
                raise Conflict(Constants.work_wrong_state)
            order.status = Status.CANCELLED
            order.save()
            record(order, "cancelled", actor)
            tell("work_order_cancelled", order, [worker_of(order)], "Cancelled", actor)
        return self._answer(self.data_cancel, order, scope)

    def approve_extract(self, scope: TenantScope, actor, order_id: int):
        """`scope` is narrowed to `work.approve`. The creator may approve too."""
        with transaction.atomic():
            order = self._lock(WorkOrder.objects.for_scope(scope).filter(pk=order_id))
            if order.status != Status.PENDING_APPROVAL:
                raise Conflict(Constants.work_wrong_state)
            order.approved_by, order.approved_budget = actor, order.budget
            order.status = resume(order)
            order.save()
            record(order, "approved", actor)
            tell("work_order_approved", order, [order.created_by_id, worker_of(order)], "Approved", actor)
        return self._answer(self.data_approve, order, scope)

    def reject_extract(self, params, scope: TenantScope, actor, order_id: int):
        with transaction.atomic():
            order = self._lock(WorkOrder.objects.for_scope(scope).filter(pk=order_id))
            if order.status != Status.PENDING_APPROVAL:
                raise Conflict(Constants.work_wrong_state)
            order.status = Status.REJECTED
            order.save()
            record(order, "rejected", actor, params.note)
            tell("work_order_rejected", order, [order.created_by_id], "Rejected", actor)
        return self._answer(self.data_reject, order, scope)

    def assign_extract(self, params, scope: TenantScope, actor, order_id: int):
        found = WorkOrder.objects.filter(pk=order_id, society_id__in=managed_societies(scope)).first()
        if found is None:
            raise Http404
        with transaction.atomic():
            # The society lock keeps the person from leaving while they are being given work.
            lock_society(scope, found.society_id)
            order = self._managed(scope, order_id)
            if order.status not in ASSIGNABLE:
                raise Conflict(Constants.work_wrong_state)
            self._give(order, params)
            order.status, order.started_at = Status.ASSIGNED, None
            order.save()
            record(order, "assigned", actor, params.note)
            tell("work_order_assigned", order, [worker_of(order)], "Assigned to you", actor)
        return self._answer(self.data_assign, order, scope)

    def start_extract(self, params, scope: TenantScope, actor, order_id: int):
        with transaction.atomic():
            order = self._worked(scope, actor, order_id)
            # An admin may record the work of someone who does not sign in, or of nobody in particular.
            startable = (Status.ASSIGNED, Status.APPROVED)
            if order.status not in startable:
                raise Conflict(Constants.work_wrong_state)
            order.status, order.started_at = Status.IN_PROGRESS, timezone.now()
            order.save()
            record(order, "started", actor, params.note)
        return self._answer(self.data_start, order, scope)

    def complete_extract(self, params, scope: TenantScope, actor, order_id: int):
        """An admin's own word completes it; anyone else's goes to an admin for review."""
        with transaction.atomic():
            order = self._worked(scope, actor, order_id)
            if order.status != Status.IN_PROGRESS:
                raise Conflict(Constants.work_wrong_state)
            if order.society_id in managed_societies(scope):
                order.status, order.completed_at = Status.COMPLETED, timezone.now()
                action = "completed"
            else:
                order.status = action = Status.IN_REVIEW
                tell("work_order_in_review", order, holders_of(order.society_id, Perm.work_manage),
                     "Ready for review", actor)
            order.save()
            record(order, str(action), actor, params.note)
            self._review_complaint(order, actor)
        return self._answer(self.data_complete, order, scope)

    def confirm_extract(self, params, scope: TenantScope, actor, order_id: int):
        with transaction.atomic():
            order = self._managed(scope, order_id)
            if order.status != Status.IN_REVIEW:
                raise Conflict(Constants.work_wrong_state)
            order.status, order.completed_at = Status.COMPLETED, timezone.now()
            order.save()
            record(order, "completed", actor, params.note)
        return self._answer(self.data_confirm, order, scope)

    def send_back_extract(self, params, scope: TenantScope, actor, order_id: int):
        with transaction.atomic():
            order = self._managed(scope, order_id)
            if order.status != Status.IN_REVIEW:
                raise Conflict(Constants.work_wrong_state)
            order.status = Status.IN_PROGRESS
            order.save()
            record(order, "sent_back", actor, params.note)
            tell("work_order_sent_back", order, [worker_of(order)], "Sent back", actor)
        return self._answer(self.data_send_back, order, scope)

    def expenses_extract(self, params: GetAll, scope: TenantScope, order_id: int):
        order = self._seen(scope, None, order_id)
        queryset = WorkOrderExpense.objects.filter(work_order=order).order_by("pk")
        found, meta = paginate(queryset.values(*EXPENSE_COLUMNS), params)
        data = money_rows(found, EXPENSE_COLUMNS, params.values)
        return success_response(self.data_get, {"data": data, **meta})

    def add_expense_extract(self, params, scope: TenantScope, actor, order_id: int):
        found = WorkOrder.objects.filter(pk=order_id, society_id__in=managed_societies(scope)).first()
        if found is None:
            raise Http404
        finance = build_scope(actor).restrict_to_permissions((Perm.expense_create,))
        if found.society_id not in finance.society_ids:
            raise PermissionDenied(Constants.forbidden)
        with transaction.atomic():
            lock_society(scope, found.society_id)
            order = self._managed(scope, order_id)
            if order.status not in SPENDABLE:
                raise Conflict(Constants.work_wrong_state)
            values = vars(params).copy()
            if not values["vendor"] and order.assigned_provider:
                values["vendor"] = order.assigned_provider.business_name
            expense: Expense = ExpenseView.add(finance, actor, order.society_id, values)
            WorkOrderExpense.objects.create(society=order.society, work_order=order, expense=expense)
            record(order, "expense_added", actor, f"Expense {expense.number}: {expense.amount}")
        data = {"expenseId": expense.pk, "number": expense.number, "status": expense.status}
        return success_response(self.data_expense, data, status.HTTP_201_CREATED)

    # Helpers.

    @staticmethod
    def _answer(message, order, scope, code: int = status.HTTP_200_OK):
        return success_response(message, rows([order.pk], scope)[0], code)

    @staticmethod
    def _ask_approval(order: WorkOrder, actor) -> None:
        if order.status == Status.PENDING_APPROVAL:
            users = holders_of(order.society_id, Perm.work_approve)
            tell("work_order_needs_approval", order, users, "Needs approval", actor)

    @staticmethod
    def _review_complaint(order: WorkOrder, actor) -> None:
        """The work behind a complaint is done: an admin looks and closes it."""
        if not order.complaint_id:
            return
        complaint = (
            Complaint.objects.select_for_update(of=("self",), no_key=True)
            .select_related("society__organization").get(pk=order.complaint_id)
        )
        if complaint.status not in (Stage.PENDING, Stage.ASSIGNED, Stage.IN_PROGRESS):
            return
        complaint.status = Stage.IN_REVIEW
        complaint.save()
        record_complaint(complaint, "in_review", actor, f"Work order {order.number} finished")
        users = [u for u in admins_of(complaint.society_id) if u != actor.pk]
        announce_complaint("complaint_in_review", complaint, users, f"Ready for review: {complaint.title}")

    @staticmethod
    def _give(order: WorkOrder, params) -> None:
        order.assigned_staff = order.assigned_provider = None
        if params.staff_id:
            order.assigned_staff = Staff.objects.filter(
                pk=params.staff_id, society_id=order.society_id, left_on__isnull=True
            ).first()
            if order.assigned_staff is None:
                raise Http404
        else:
            order.assigned_provider = ServiceProvider.objects.filter(
                pk=params.provider_id, society_id=order.society_id, is_active=True
            ).first()
            if order.assigned_provider is None:
                raise Http404

    @staticmethod
    def _seen(scope: TenantScope, user, order_id: int) -> WorkOrder:
        allowed = WorkOrder.objects.filter(society_id__in=viewed_societies(scope))
        if user is not None:
            allowed = allowed | WorkOrder.objects.filter(assigned_to(scope, user))
        order = WorkOrder.objects.filter(pk=order_id, pk__in=allowed.values("pk")).first()
        if order is None:
            raise Http404
        return order

    @staticmethod
    def _lock(queryset) -> WorkOrder:
        order = (
            queryset.select_for_update(of=("self",), no_key=True)
            .select_related("society__organization")
            .first()
        )
        if order is None:
            raise Http404
        return order

    def _managed(self, scope: TenantScope, order_id: int) -> WorkOrder:
        return self._lock(WorkOrder.objects.filter(pk=order_id, society_id__in=managed_societies(scope)))

    def _worked(self, scope: TenantScope, user, order_id: int) -> WorkOrder:
        allowed = WorkOrder.objects.filter(society_id__in=managed_societies(scope)) | (
            WorkOrder.objects.filter(assigned_to(scope, user))
        )
        return self._lock(WorkOrder.objects.filter(pk=order_id, pk__in=allowed.values("pk")))
