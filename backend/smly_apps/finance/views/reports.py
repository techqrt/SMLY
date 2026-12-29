"""Dashboard, cash flow and balance sheet, worked out from the ledger. One set of figures per society."""
from decimal import Decimal

from django.db.models import Count, F, Sum
from django.db.models.functions import Coalesce, TruncMonth
from django.http import Http404
from rest_framework.response import Response

from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.access import resident_societies, staff_societies
from smly_apps.finance.dataclasses.request import ReportRequest
from smly_apps.finance.models import Expense, Fund, LedgerEntry
from smly_apps.maintenance.billing import add_months, month_start
from smly_apps.maintenance.models import Bill
from smly_apps.organizations.dates import today
from smly_apps.organizations.models import Society
from smly_apps.organizations.settings_registry import currency_of
from smly_apps.payments.models import GatewayTransaction

ZERO = Decimal("0.00")
DUE = F("charges_total") + F("penalty_total") + F("adjustment_total") - F("paid_total")
KINDS = {
    "opening": "opening",
    "bill_payment": "collections",
    "income": "otherIncome",
    "refund": "refunds",
    "expense": "expenses",
}
DASHBOARD_MONTHS = 6


def _text(value) -> str:
    return f"{value or ZERO:.2f}"


def monthly_flow(society_ids, from_date=None, to_date=None) -> dict:
    """society: month: kind: signed amount. A reversal counts against what it reverses; transfers net out."""
    entries = LedgerEntry.objects.filter(society_id__in=society_ids)
    if from_date:
        entries = entries.filter(entry_date__gte=from_date)
    if to_date:
        entries = entries.filter(entry_date__lte=to_date)
    found = (
        entries.annotate(kind=Coalesce("reverses__entry_type", "entry_type"), month=TruncMonth("entry_date"))
        .values("society_id", "month", "kind")
        .annotate(total=Sum("amount"))
    )
    result: dict = {}
    for row in found:
        if row["kind"] not in KINDS:
            continue
        month = result.setdefault(row["society_id"], {}).setdefault(row["month"], dict.fromkeys(KINDS.values(), ZERO))
        month[KINDS[row["kind"]]] += row["total"]
    return result


class ReportView:
    data_get = "Data fetched successfully"

    def dashboard_extract(self, params: ReportRequest, scope: TenantScope, user) -> Response:
        staff, resident = staff_societies(scope), resident_societies(scope, user)
        societies = self._societies(params, staff | resident)
        result = []
        for pk, society in societies.items():
            now = today(society)
            first = add_months(month_start(now), 1 - DASHBOARD_MONTHS)
            flow = monthly_flow([pk], first).get(pk, {})
            funds = list(Fund.objects.filter(society_id=pk, is_active=True).order_by("name"))
            data = {
                "societyId": pk,
                "currency": currency_of(society),
                "funds": [{"fundId": f.pk, "name": f.name, "balance": _text(f.balance)} for f in funds],
                "totalBalance": _text(sum((f.balance for f in funds), ZERO)),
                "months": [
                    {
                        "month": f"{month:%Y-%m}",
                        "income": _text(v["collections"] + v["otherIncome"] + v["refunds"]),
                        "expense": _text(-v["expenses"]),
                    }
                    for month, v in sorted(flow.items())
                ],
            }
            if pk in staff:
                data.update(self._staff_figures(pk, now, flow.get(month_start(now))))
            result.append(data)
        return success_response(self.data_get, {"societies": result})

    def cash_flow_extract(self, params: ReportRequest, scope: TenantScope) -> Response:
        societies = self._societies(params, scope.society_ids)
        flow = monthly_flow(societies, params.from_date, params.to_date)
        result = []
        for pk, society in societies.items():
            months = [
                {
                    "month": f"{month:%Y-%m}",
                    **{name: _text(value) for name, value in values.items()},
                    "net": _text(sum(values.values(), ZERO)),
                }
                for month, values in sorted(flow.get(pk, {}).items())
            ]
            result.append({"societyId": pk, "currency": currency_of(society), "months": months})
        return success_response(self.data_get, {"societies": result})

    def balance_sheet_extract(self, params: ReportRequest, scope: TenantScope) -> Response:
        societies = self._societies(params, scope.society_ids)
        result = []
        for pk, society in societies.items():
            as_of = params.as_of or today(society)
            balances = dict(
                LedgerEntry.objects.filter(society_id=pk, entry_date__lte=as_of)
                .values_list("fund_id")
                .annotate(total=Sum("amount"))
            )
            funds = Fund.objects.filter(society_id=pk).order_by("name")
            total = sum(balances.values(), ZERO)
            dues = self._dues(pk)["total"] or ZERO
            held = GatewayTransaction.objects.filter(society_id=pk).aggregate(total=Sum("unapplied_amount"))
            result.append(
                {
                    "societyId": pk,
                    "currency": currency_of(society),
                    "asOf": str(as_of),
                    "funds": [
                        {"fundId": f.pk, "name": f.name, "balance": _text(balances.get(f.pk))} for f in funds
                    ],
                    "totalFunds": _text(total),
                    # These two are as they stand now, whatever date was asked.
                    "maintenanceDues": _text(dues),
                    "unappliedOnline": _text(held["total"]),
                    "netPosition": _text(total + dues),
                }
            )
        return success_response(self.data_get, {"societies": result})

    def _staff_figures(self, society_id: int, now, month: dict | None) -> dict:
        month = month or dict.fromkeys(KINDS.values(), ZERO)
        waiting = Expense.objects.filter(society_id=society_id, status=Expense.Status.SUBMITTED).aggregate(
            count=Count("pk"), total=Sum("amount")
        )
        held = GatewayTransaction.objects.filter(society_id=society_id).aggregate(total=Sum("unapplied_amount"))
        return {
            "thisMonth": {
                "collections": _text(month["collections"] + month["refunds"]),
                "otherIncome": _text(month["otherIncome"]),
                "expenses": _text(-month["expenses"]),
            },
            "outstandingDues": _text(self._dues(society_id)["total"]),
            "overdueDues": _text(self._dues(society_id, due_date__lt=now)["total"]),
            "unappliedOnline": _text(held["total"]),
            "pendingApproval": {"count": waiting["count"], "amount": _text(waiting["total"])},
        }

    @staticmethod
    def _dues(society_id: int, **more) -> dict:
        open_bills = Bill.objects.filter(
            society_id=society_id, status__in=(Bill.Status.UNPAID, Bill.Status.PART_PAID), **more
        )
        return open_bills.aggregate(total=Sum(DUE))

    @staticmethod
    def _societies(params: ReportRequest, allowed) -> dict:
        ids = allowed
        if params.society_id:
            if params.society_id not in allowed:
                raise Http404
            ids = {params.society_id}
        return Society.objects.select_related("organization").in_bulk(ids)
