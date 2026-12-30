"""Expense categories, expenses and their approval. Money leaves the fund at approval."""
import hashlib
import json

from django.db import transaction
from django.db.models import Max, Sum
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.access.permission_registry import Perm
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.access import staff_societies, visible_expenses
from smly_apps.finance.dataclasses.request import (
    CreateCategoryRequest,
    CreateExpenseRequest,
    ReasonRequest,
)
from smly_apps.finance.ledger import book_date, lock_funds, post, require_held
from smly_apps.finance.models import Expense, ExpenseAttachment, ExpenseCategory, Fund, LedgerEntry
from smly_apps.finance.views.common import money_rows
from smly_apps.finance.views.fund import find_fund
from smly_apps.organizations.dates import today
from smly_apps.organizations.views.common import apply_changes
from smly_apps.service_providers.models import ProviderInvoice
from smly_apps.units.views.common import lock_society
from smly_apps.work_orders.models import WorkOrder, WorkOrderExpense

Status = Expense.Status
EDITABLE = (Status.DRAFT, Status.REJECTED)

CATEGORY_COLUMNS = {
    "id": "categoryId",
    "society_id": "societyId",
    "name": "name",
    "description": "description",
    "is_active": "isActive",
}
PUBLIC_COLUMNS = {
    "id": "expenseId",
    "society_id": "societyId",
    "number": "number",
    "category__name": "categoryName",
    "amount": "amount",
    "expense_date": "expenseDate",
    "vendor": "vendor",
    "description": "description",
    "place": "place",
}
STAFF_COLUMNS = {
    **PUBLIC_COLUMNS,
    "category_id": "categoryId",
    "fund_id": "fundId",
    "method": "method",
    "reference": "reference",
    "status": "status",
    "reason": "reason",
    "created_by__name": "createdBy",
    "decided_by__name": "decidedBy",
    "decided_at": "decidedAt",
}


def expense_rows(ids: list, staff_of: frozenset, values: str = "") -> list:
    """Staff see the whole record; a resident sees what was spent, on what and the bills."""
    found = {row["id"]: row for row in Expense.objects.filter(pk__in=ids).values(*STAFF_COLUMNS)}
    rows = [found[pk] for pk in ids]
    files: dict = {}
    for row in ExpenseAttachment.objects.filter(expense_id__in=ids).order_by("pk"):
        files.setdefault(row.expense_id, []).append(
            {"fileId": row.pk, "name": row.name, "contentType": row.content_type, "size": row.size}
        )
    result = []
    for row in rows:
        columns = STAFF_COLUMNS if row["society_id"] in staff_of else PUBLIC_COLUMNS
        kept = {name: row[name] for name in columns}
        data = money_rows([kept], columns, values)[0]
        if not values:
            data["attachments"] = files.get(row["id"], [])
        result.append(data)
    return result


def lock_expense(scope: TenantScope, expense_id: int) -> Expense:
    expense = (
        Expense.objects.for_scope(scope)
        .select_for_update(of=("self",), no_key=True)
        .select_related("society__organization", "ledger_entry")
        .filter(pk=expense_id)
        .first()
    )
    if expense is None:
        raise Http404
    return expense


def _within_work_budget(expense: Expense) -> None:
    """A work order's expense may have been changed since it was added."""
    link = WorkOrderExpense.objects.filter(expense=expense).values_list("work_order_id", flat=True).first()
    if link is None:
        return
    order = WorkOrder.objects.select_for_update(no_key=True).get(pk=link)
    approved = WorkOrderExpense.objects.filter(work_order=order, expense__status=Status.APPROVED)
    total = expense.amount + (approved.exclude(expense=expense).aggregate(t=Sum("expense__amount"))["t"] or 0)
    if order.approved_budget is not None and total > order.approved_budget:
        raise Conflict(Constants.expense_over_work_budget.format(budget=f"{order.approved_budget:.2f}"))


def _audit(action: str, row, actor, values: dict) -> None:
    record_audit(
        action=action, entity=row, actor=actor, new_values=values,
        organization_id=row.organization_id, society_id=row.society_id,
    )


class ExpenseCategoryView:
    data_get = "Data fetched successfully"
    data_create = "Category created successfully"
    data_update = "Category updated successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope) -> Response:
        queryset = apply_list_params(
            ExpenseCategory.objects.for_scope(scope).order_by("name", "pk"), params, search_fields=("name",)
        )
        rows, meta = paginate(queryset.values(*CATEGORY_COLUMNS), params)
        return success_response(self.data_get, {"data": money_rows(rows, CATEGORY_COLUMNS, params.values), **meta})

    def create_extract(self, params: CreateCategoryRequest, scope: TenantScope, actor) -> Response:
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            category = ExpenseCategory.objects.create(
                society=society, name=params.name, description=params.description
            )
            _audit("expense_category_created", category, actor, {"name": category.name})
        return success_response(self.data_create, self._data(category), status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, category_id: int) -> Response:
        with transaction.atomic():
            category = ExpenseCategory.objects.for_scope(scope).filter(pk=category_id).first()
            if category is None:
                raise Http404
            apply_changes(
                category, changes, actor, "expense_category_updated",
                organization_id=category.organization_id, society_id=category.society_id,
            )
        return success_response(self.data_update, self._data(category))

    @staticmethod
    def _data(category: ExpenseCategory) -> dict:
        rows = list(ExpenseCategory.objects.filter(pk=category.pk).values(*CATEGORY_COLUMNS))
        return money_rows(rows, CATEGORY_COLUMNS)[0]


class ExpenseView:
    data_get = "Data fetched successfully"
    data_create = "Expense saved as a draft"
    data_repeat = "This expense was already saved"
    data_update = "Expense updated successfully"
    data_submit = "Expense submitted for approval"
    data_approve = "Expense approved"
    data_reject = "Expense rejected"
    data_cancel = "Expense cancelled"

    def get_all_extract(self, params: GetAll, scope: TenantScope, user) -> Response:
        queryset = apply_list_params(
            visible_expenses(scope, user).order_by("-expense_date", "-pk"), params,
            search_fields=("vendor", "description"), date_field="expense_date",
        )
        rows, meta = paginate(queryset.values_list("pk", flat=True), params)
        data = expense_rows(rows, staff_societies(scope), params.values)
        return success_response(self.data_get, {"data": data, **meta})

    def get_extract(self, scope: TenantScope, user, expense_id: int) -> Response:
        if not visible_expenses(scope, user).filter(pk=expense_id).exists():
            raise Http404
        return success_response(self.data_get, expense_rows([expense_id], staff_societies(scope))[0])

    def create_extract(self, params: CreateExpenseRequest, key: str, scope: TenantScope, actor) -> Response:
        if not key or len(key) > 80:
            raise ValidationError({"Idempotency-Key": "Send this header, at most 80 characters"})
        values = vars(params).copy()
        confirmed = values.pop("confirm")
        sent = [str(values[name]) for name in sorted(values)]
        digest = hashlib.sha256(json.dumps(sent).encode()).hexdigest()
        society_id = find_fund(scope, params.fund_id).society_id
        with transaction.atomic():
            society = lock_society(scope, society_id)
            earlier = Expense.objects.filter(society=society, idempotency_key=key).first()
            if earlier:
                if earlier.request_hash != digest:
                    raise Conflict(Constants.expense_key_reused)
                return success_response(self.data_repeat, self._data(earlier))
            if not confirmed and self._same(society, params):
                raise Conflict(Constants.expense_duplicate)
            values.update(idempotency_key=key, request_hash=digest)
            expense = self.add(scope, actor, society_id, values)
        return success_response(self.data_create, self._data(expense), status.HTTP_201_CREATED)

    @staticmethod
    def _same(society, params: CreateExpenseRequest) -> bool:
        """The same bill of the same vendor. Without a number, also the same day and words."""
        found = Expense.objects.filter(
            society=society, amount=params.amount, vendor__iexact=params.vendor,
            reference__iexact=params.reference,
        ).exclude(status__in=(Status.CANCELLED, Status.REJECTED))
        if not params.reference:
            on = params.expense_date or today(society)
            found = found.filter(expense_date=on, description__iexact=params.description)
        return found.exists()

    @classmethod
    def add(cls, scope: TenantScope, actor, society_id: int, values: dict) -> Expense:
        """A new draft. Call inside a transaction."""
        society = lock_society(scope, society_id)
        fund = cls._check(society_id, values["category_id"], values["fund_id"])
        number = (Expense.objects.filter(society=society).aggregate(last=Max("number"))["last"] or 0) + 1
        values["expense_date"] = book_date(society, values["expense_date"], "expense_date", fund)
        expense = Expense.objects.create(society=society, number=number, created_by=actor, **values)
        _audit("expense_created", expense, actor, {"amount": expense.amount, "number": number})
        return expense

    def update_extract(self, changes: dict, scope: TenantScope, actor, expense_id: int) -> Response:
        with transaction.atomic():
            expense = lock_expense(scope, expense_id)
            if expense.status not in EDITABLE:
                raise Conflict(Constants.expense_not_editable)
            if changes.get("amount", expense.amount) != expense.amount:
                if ProviderInvoice.objects.filter(expense=expense).exists():
                    raise Conflict(Constants.invoice_amount_fixed)
            fund = self._check(
                expense.society_id,
                changes.get("category_id", expense.category_id),
                changes.get("fund_id", expense.fund_id),
            )
            if "expense_date" in changes or "fund_id" in changes:
                on = changes.get("expense_date", expense.expense_date)
                book_date(expense.society, on, "expense_date", fund)
            apply_changes(
                expense, changes, actor, "expense_updated",
                organization_id=expense.organization_id, society_id=expense.society_id,
            )
        return success_response(self.data_update, self._data(expense))

    def submit_extract(self, scope: TenantScope, actor, expense_id: int) -> Response:
        with transaction.atomic():
            # A fund is deactivated under the society's lock, and must see this expense waiting.
            found = Expense.objects.for_scope(scope).filter(pk=expense_id).first()
            if found is None:
                raise Http404
            lock_society(scope, found.society_id)
            expense = self._move(scope, expense_id, EDITABLE, Status.SUBMITTED)
            if not expense.fund.is_active:
                raise Conflict(Constants.fund_inactive)
            expense.submitted_by, expense.reason = actor, ""
            expense.decided_by = expense.decided_at = None
            expense.save()
            _audit("expense_submitted", expense, actor, {"amount": expense.amount})
        return success_response(self.data_submit, self._data(expense))

    def approve_extract(self, scope: TenantScope, actor, expense_id: int) -> Response:
        with transaction.atomic():
            expense = self._move(scope, expense_id, (Status.SUBMITTED,), Status.APPROVED)
            fund = lock_funds(scope, [expense.fund_id])[expense.fund_id]
            _within_work_budget(expense)
            require_held(fund, expense.amount, expense.expense_date)
            expense.ledger_entry = post(
                fund, -expense.amount, LedgerEntry.Type.EXPENSE, expense.expense_date, actor,
                expense.description[:300],
            )
            expense.decided_by, expense.decided_at = actor, timezone.now()
            expense.save()
            _audit("expense_approved", expense, actor, {"amount": expense.amount, "fund_id": fund.pk})
        return success_response(self.data_approve, self._data(expense))

    def reject_extract(self, params: ReasonRequest, scope: TenantScope, actor, expense_id: int) -> Response:
        with transaction.atomic():
            expense = self._move(scope, expense_id, (Status.SUBMITTED,), Status.REJECTED)
            expense.decided_by, expense.decided_at, expense.reason = actor, timezone.now(), params.reason
            expense.save()
            _audit("expense_rejected", expense, actor, {"reason": params.reason})
        return success_response(self.data_reject, self._data(expense))

    def cancel_extract(self, scope: TenantScope, actor, expense_id: int) -> Response:
        """An approved expense also gives its money back, and needs the approve permission."""
        with transaction.atomic():
            expense = lock_expense(scope, expense_id)
            may = scope.restrict_to_permissions(
                (Perm.expense_approve if expense.status == Status.APPROVED else Perm.expense_create,)
            )
            if expense.society_id not in may.society_ids:
                raise Http404
            if expense.status == Status.CANCELLED:
                raise Conflict(Constants.expense_wrong_state)
            if expense.gateway_transaction_id:
                raise Conflict(Constants.gateway_fee_kept)
            if expense.status == Status.APPROVED:
                fund = lock_funds(scope, [expense.fund_id])[expense.fund_id]
                post(
                    fund, expense.amount, LedgerEntry.Type.REVERSAL, today(expense.society), actor,
                    "Expense cancelled", reverses=expense.ledger_entry,
                )
            expense.status, expense.decided_by, expense.decided_at = Status.CANCELLED, actor, timezone.now()
            expense.save()
            # The invoice it came from is owed again.
            for invoice in ProviderInvoice.objects.filter(expense=expense, status=ProviderInvoice.Status.EXPENSED):
                invoice.status = ProviderInvoice.Status.OPEN
                invoice.save(update_fields=["status", "updated_at"])
            _audit("expense_cancelled", expense, actor, {"amount": expense.amount})
        return success_response(self.data_cancel, self._data(expense))

    @staticmethod
    def _move(scope: TenantScope, expense_id: int, allowed: tuple, to: str) -> Expense:
        expense = lock_expense(scope, expense_id)
        if expense.status not in allowed:
            raise Conflict(Constants.expense_wrong_state)
        expense.status = to
        return expense

    @staticmethod
    def _check(society_id: int, category_id: int, fund_id: int) -> Fund:
        category = ExpenseCategory.objects.filter(pk=category_id, society_id=society_id).first()
        fund = Fund.objects.filter(pk=fund_id, society_id=society_id).first()
        if category is None or fund is None:
            raise Http404
        if not category.is_active:
            raise Conflict(Constants.category_inactive)
        if not fund.is_active:
            raise Conflict(Constants.fund_inactive)
        return fund

    @staticmethod
    def _data(expense: Expense) -> dict:
        return expense_rows([expense.pk], frozenset({expense.society_id}))[0]
