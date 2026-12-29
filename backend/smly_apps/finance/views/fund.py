from django.db import transaction
from django.http import Http404
from rest_framework import status
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.dataclasses.request import CreateFundRequest, OpeningBalanceRequest
from smly_apps.finance.ledger import lock_funds, post
from smly_apps.finance.models import Fund, LedgerEntry
from smly_apps.finance.views.common import entry_rows, money_rows
from smly_apps.organizations.dates import past_date
from smly_apps.organizations.views.common import apply_changes
from smly_apps.units.views.common import lock_society

FUND_COLUMNS = {
    "id": "fundId",
    "society_id": "societyId",
    "name": "name",
    "fund_type": "fundType",
    "description": "description",
    "balance": "balance",
    "is_active": "isActive",
    "created_at": "createdAt",
}


def find_fund(scope: TenantScope, fund_id: int) -> Fund:
    fund = Fund.objects.for_scope(scope).filter(pk=fund_id).first()
    if fund is None:
        raise Http404
    return fund


class FundView:
    data_get = "Data fetched successfully"
    data_create = "Fund created successfully"
    data_update = "Fund updated successfully"
    data_opening = "Opening balance recorded"

    def get_all_extract(self, params: GetAll, scope: TenantScope) -> Response:
        queryset = apply_list_params(
            Fund.objects.for_scope(scope).order_by("name", "pk"), params, search_fields=("name",)
        )
        rows, meta = paginate(queryset.values(*FUND_COLUMNS), params)
        return success_response(self.data_get, {"data": money_rows(rows, FUND_COLUMNS, params.values), **meta})

    def get_extract(self, scope: TenantScope, fund_id: int) -> Response:
        return success_response(self.data_get, self._data(find_fund(scope, fund_id)))

    def create_extract(self, params: CreateFundRequest, scope: TenantScope, actor) -> Response:
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            fund = Fund.objects.create(
                society=society, name=params.name, fund_type=params.fund_type, description=params.description
            )
            self._audit("fund_created", fund, actor, {"name": fund.name, "fund_type": fund.fund_type})
            if params.opening_balance is not None:
                on = past_date(society, params.entry_date, "entry_date")
                post(fund, params.opening_balance, LedgerEntry.Type.OPENING, on, actor, "Opening balance")
        return success_response(self.data_create, self._data(fund), status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, fund_id: int) -> Response:
        with transaction.atomic():
            fund = lock_funds(scope, [fund_id])[fund_id]
            if changes.get("is_active") is False and fund.balance != 0:
                raise Conflict(Constants.fund_has_balance)
            apply_changes(
                fund, changes, actor, "fund_updated",
                organization_id=fund.organization_id, society_id=fund.society_id,
            )
        return success_response(self.data_update, self._data(fund))

    def opening_extract(
        self, params: OpeningBalanceRequest, scope: TenantScope, actor, fund_id: int
    ) -> Response:
        with transaction.atomic():
            fund = lock_funds(scope, [fund_id])[fund_id]
            if fund.entries.filter(entry_type=LedgerEntry.Type.OPENING, reversed_by__isnull=True).exists():
                raise Conflict(Constants.opening_exists)
            on = past_date(fund.society, params.entry_date, "entry_date")
            entry = post(
                fund, params.amount, LedgerEntry.Type.OPENING, on, actor,
                params.description or "Opening balance",
            )
        data = entry_rows(LedgerEntry.objects.filter(pk=entry.pk))[0]
        return success_response(self.data_opening, data, status.HTTP_201_CREATED)

    @staticmethod
    def _data(fund: Fund) -> dict:
        return money_rows(list(Fund.objects.filter(pk=fund.pk).values(*FUND_COLUMNS)), FUND_COLUMNS)[0]

    @staticmethod
    def _audit(action: str, fund: Fund, actor, values: dict) -> None:
        record_audit(
            action=action,
            entity=fund,
            actor=actor,
            organization_id=fund.organization_id,
            society_id=fund.society_id,
            new_values=values,
        )
