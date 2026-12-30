"""Money other than maintenance. A correction posts new entries; nothing is rewritten."""
import hashlib
import json

from django.db import transaction
from django.db.models import Max
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.dataclasses.request import CreateIncomeRequest, ReasonRequest
from smly_apps.finance.ledger import book_date, lock_funds, post, require_history
from smly_apps.finance.models import Income, LedgerEntry
from smly_apps.finance.views.common import money_rows
from smly_apps.finance.views.fund import find_fund
from smly_apps.organizations.dates import today
from smly_apps.units.views.common import lock_society

COLUMNS = {
    "id": "incomeId",
    "society_id": "societyId",
    "number": "number",
    "fund_id": "fundId",
    "amount": "amount",
    "received_on": "receivedOn",
    "source": "source",
    "received_from": "receivedFrom",
    "method": "method",
    "reference": "reference",
    "notes": "notes",
    "cancelled_at": "cancelledAt",
    "cancel_reason": "cancelReason",
    "created_by__name": "createdBy",
}
LEDGER_FIELDS = ("fund_id", "amount", "received_on")


def _lock(scope: TenantScope, income_id: int) -> Income:
    # The ledger entry is not joined: a parallel edit replaces it, and the join would then
    # drop the row for whoever was waiting. It is read after the lock instead.
    income = (
        Income.objects.for_scope(scope)
        .select_for_update(of=("self",), no_key=True)
        .select_related("society__organization")
        .filter(pk=income_id)
        .first()
    )
    if income is None:
        raise Http404
    return income


class IncomeView:
    data_get = "Data fetched successfully"
    data_create = "Income recorded"
    data_repeat = "This income was already recorded"
    data_update = "Income updated successfully"
    data_cancel = "Income cancelled"

    def get_all_extract(self, params: GetAll, scope: TenantScope) -> Response:
        queryset = apply_list_params(
            Income.objects.for_scope(scope).order_by("-received_on", "-pk"), params,
            search_fields=("source", "received_from", "reference"), date_field="received_on",
        )
        rows, meta = paginate(queryset.values(*COLUMNS), params)
        return success_response(self.data_get, {"data": money_rows(rows, COLUMNS, params.values), **meta})

    def get_extract(self, scope: TenantScope, income_id: int) -> Response:
        income = Income.objects.for_scope(scope).filter(pk=income_id).first()
        if income is None:
            raise Http404
        return success_response(self.data_get, self._data(income))

    def create_extract(self, params: CreateIncomeRequest, key: str, scope: TenantScope, actor) -> Response:
        if not key or len(key) > 80:
            raise ValidationError({"Idempotency-Key": "Send this header, at most 80 characters"})
        sent = [params.fund_id, f"{params.amount:.2f}", params.source, str(params.received_on), params.method,
                params.received_from, params.reference, params.notes]
        digest = hashlib.sha256(json.dumps(sent).encode()).hexdigest()
        society_id = find_fund(scope, params.fund_id).society_id
        with transaction.atomic():
            society = lock_society(scope, society_id)
            earlier = Income.objects.filter(society=society, idempotency_key=key).first()
            if earlier:
                if earlier.request_hash != digest:
                    raise Conflict(Constants.income_key_reused)
                return success_response(self.data_repeat, self._data(earlier))
            fund = lock_funds(scope, [params.fund_id])[params.fund_id]
            on = book_date(society, params.received_on, "received_on", fund)
            if not params.confirm and self._same(society, params, on):
                raise Conflict(Constants.income_duplicate)
            entry = post(fund, params.amount, LedgerEntry.Type.INCOME, on, actor, params.source)
            number = (Income.objects.filter(society=society).aggregate(last=Max("number"))["last"] or 0) + 1
            income = Income.objects.create(
                society=society, number=number, fund=fund, amount=params.amount, received_on=on,
                source=params.source, received_from=params.received_from, method=params.method,
                reference=params.reference, notes=params.notes, ledger_entry=entry, created_by=actor,
                idempotency_key=key, request_hash=digest,
            )
            self._audit("income_recorded", income, actor, {"amount": income.amount, "fund_id": fund.pk})
        return success_response(self.data_create, self._data(income), status.HTTP_201_CREATED)

    @staticmethod
    def _same(society, params: CreateIncomeRequest, on) -> bool:
        """The same money from the same payer. Without a reference, only on the same day."""
        found = Income.objects.filter(
            society=society, cancelled_at__isnull=True, amount=params.amount, source__iexact=params.source,
            received_from__iexact=params.received_from, reference__iexact=params.reference,
        )
        if not params.reference:
            found = found.filter(received_on=on, method=params.method)
        return found.exists()

    def update_extract(self, changes: dict, scope: TenantScope, actor, income_id: int) -> Response:
        with transaction.atomic():
            income = _lock(scope, income_id)
            if income.cancelled_at:
                raise Conflict(Constants.income_cancelled)
            changed = {name: value for name, value in changes.items() if getattr(income, name) != value}
            if changed:
                old = {name: getattr(income, name) for name in changed}
                self._repost(scope, income, changed, actor)
                for name, value in changed.items():
                    setattr(income, name, value)
                income.save()
                record_audit(
                    action="income_updated", entity=income, actor=actor, old_values=old, new_values=changed,
                    organization_id=income.organization_id, society_id=income.society_id,
                )
        return success_response(self.data_update, self._data(income))

    def cancel_extract(self, params: ReasonRequest, scope: TenantScope, actor, income_id: int) -> Response:
        with transaction.atomic():
            income = _lock(scope, income_id)
            if income.cancelled_at:
                raise Conflict(Constants.income_cancelled)
            fund = lock_funds(scope, [income.fund_id])[income.fund_id]
            post(
                fund, -income.amount, LedgerEntry.Type.REVERSAL, today(income.society), actor, params.reason,
                reverses=income.ledger_entry,
            )
            income.cancelled_at, income.cancel_reason = timezone.now(), params.reason
            income.save(update_fields=["cancelled_at", "cancel_reason", "updated_at"])
            self._audit("income_cancelled", income, actor, {"reason": params.reason})
        return success_response(self.data_cancel, self._data(income))

    @staticmethod
    def _repost(scope: TenantScope, income: Income, changed: dict, actor) -> None:
        if not any(name in changed for name in LEDGER_FIELDS):
            return
        fund_id = changed.get("fund_id", income.fund_id)
        funds = lock_funds(scope, [income.fund_id, fund_id])
        if funds[fund_id].society_id != income.society_id:
            raise Http404
        old_entry = income.ledger_entry
        amount = changed.get("amount", income.amount)
        on = income.received_on
        if "fund_id" in changed or "received_on" in changed:
            on = book_date(income.society, changed.get("received_on", on), "received_on", funds[fund_id])
        # The old money leaves on its own date; the fund must be able to have done without it.
        moves = [(old_entry.entry_date, -income.amount)]
        if fund_id == income.fund_id:
            moves.append((on, amount))
        require_history(funds[income.fund_id], moves)
        # The new entry goes first, so raising an amount never dips the fund below zero.
        income.ledger_entry = post(
            funds[fund_id], amount, LedgerEntry.Type.INCOME, on, actor,
            changed.get("source", income.source),
        )
        # Dated like the entry it undoes, so a correction never shifts money between months.
        post(
            funds[income.fund_id], -income.amount, LedgerEntry.Type.REVERSAL, old_entry.entry_date, actor,
            "Income corrected", reverses=old_entry,
        )

    @staticmethod
    def _data(income: Income) -> dict:
        return money_rows(list(Income.objects.filter(pk=income.pk).values(*COLUMNS)), COLUMNS)[0]

    @staticmethod
    def _audit(action: str, income: Income, actor, values: dict) -> None:
        record_audit(
            action=action, entity=income, actor=actor, new_values=values,
            organization_id=income.organization_id, society_id=income.society_id,
        )
