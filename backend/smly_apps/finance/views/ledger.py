from django.db import transaction
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.common.exceptions import Conflict
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.dataclasses.request import ReverseRequest
from smly_apps.finance.ledger import lock_funds, post, require_held
from smly_apps.finance.models import LedgerEntry
from smly_apps.finance.views.common import ENTRY_COLUMNS, entry_rows, money_rows
from smly_apps.finance.views.fund import find_fund
from smly_apps.organizations.dates import past_date

REVERSIBLE = (LedgerEntry.Type.OPENING, LedgerEntry.Type.TRANSFER)


class LedgerView:
    data_get = "Data fetched successfully"
    data_reverse = "Entry reversed successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope, fund_id: int | None = None) -> Response:
        queryset = LedgerEntry.objects.for_scope(scope)
        if fund_id:
            queryset = queryset.filter(fund=find_fund(scope, fund_id))
        queryset = apply_list_params(
            queryset.order_by("-pk"), params, search_fields=("description",), date_field="entry_date"
        )
        rows, meta = paginate(queryset.values(*ENTRY_COLUMNS), params)
        return success_response(self.data_get, {"data": money_rows(rows, ENTRY_COLUMNS, params.values), **meta})

    def get_extract(self, scope: TenantScope, entry_id: int) -> Response:
        entry = self._find(scope, entry_id)
        return success_response(self.data_get, entry_rows(LedgerEntry.objects.filter(pk=entry.pk))[0])

    def reverse_extract(self, params: ReverseRequest, scope: TenantScope, actor, entry_id: int) -> Response:
        """Posts the opposite amount. A transfer is reversed on both sides or not at all."""
        with transaction.atomic():
            entry = self._find(scope, entry_id)
            if entry.entry_type not in REVERSIBLE:
                raise Conflict(Constants.entry_not_reversible)
            originals = [entry]
            if entry.transfer_id:
                originals = list(
                    LedgerEntry.objects.filter(transfer_id=entry.transfer_id, reverses__isnull=True).order_by("pk")
                )
            funds = lock_funds(scope, [original.fund_id for original in originals])
            # Read after the locks: a parallel reversal has committed by now.
            if LedgerEntry.objects.filter(reverses__in=originals).exists():
                raise Conflict(Constants.entry_reversed)
            on = past_date(funds[entry.fund_id].society, params.entry_date, "entry_date")
            if on < entry.entry_date:
                raise ValidationError({"entry_date": "A reversal cannot be dated before the entry"})
            for original in originals:
                if original.amount > 0:
                    require_held(funds[original.fund_id], original.amount, on)
            made = [
                post(
                    funds[original.fund_id], -original.amount, LedgerEntry.Type.REVERSAL, on, actor,
                    params.reason, transfer=original.transfer, reverses=original,
                ).pk
                for original in originals
            ]
        data = entry_rows(LedgerEntry.objects.filter(pk__in=made).order_by("pk"))
        return success_response(self.data_reverse, data, status.HTTP_201_CREATED)

    @staticmethod
    def _find(scope: TenantScope, entry_id: int) -> LedgerEntry:
        entry = LedgerEntry.objects.for_scope(scope).filter(pk=entry_id).first()
        if entry is None:
            raise Http404
        return entry
