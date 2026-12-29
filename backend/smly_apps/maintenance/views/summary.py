"""Collection, pending and month by month totals. Amounts of different currencies are never added."""
from decimal import Decimal

from django.db.models import Count, F, Q, Sum
from django.http import Http404
from rest_framework.response import Response

from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.maintenance.dataclasses.request import SummaryRequest
from smly_apps.maintenance.models import Bill, BillPayment
from smly_apps.organizations.dates import today
from smly_apps.organizations.models import Society
from smly_apps.organizations.settings_registry import currency_of

ZERO = Decimal("0.00")
DUE = F("charges_total") + F("penalty_total") + F("adjustment_total") - F("paid_total")


class SummaryView:
    data_get = "Data fetched successfully"

    def collection_extract(self, params: SummaryRequest, scope: TenantScope) -> Response:
        societies = self._societies(params, scope)
        payments = BillPayment.objects.filter(society_id__in=societies, reversed_at__isnull=True)
        if params.from_date:
            payments = payments.filter(paid_on__gte=params.from_date)
        if params.to_date:
            payments = payments.filter(paid_on__lte=params.to_date)
        rows = [
            {"societyId": row["society_id"], "method": row["method"], "collected": row["amount_sum"],
             "payments": row["count"]}
            for row in payments.values("society_id", "method")
            .annotate(amount_sum=Sum(F("amount") - F("refunded_amount")), count=Count("pk"))
            .order_by("society_id", "method")
        ]
        return self._respond(societies, rows, ("collected",))

    def pending_extract(self, params: SummaryRequest, scope: TenantScope) -> Response:
        societies = self._societies(params, scope)
        rows = []
        for pk, society in societies.items():
            found = self._bills(params, [pk]).filter(status__in=(Bill.Status.UNPAID, Bill.Status.PART_PAID)).aggregate(
                pending=Sum(DUE), overdue=Sum(DUE, filter=Q(due_date__lt=today(society))), count=Count("pk")
            )
            rows.append(
                {"societyId": pk, "pending": found["pending"] or ZERO, "overdue": found["overdue"] or ZERO,
                 "bills": found["count"]}
            )
        return self._respond(societies, rows, ("pending", "overdue"))

    def monthly_extract(self, params: SummaryRequest, scope: TenantScope) -> Response:
        societies = self._societies(params, scope)
        found = (
            self._bills(params, societies)
            .values("society_id", "period")
            .annotate(
                billed=Sum(F("charges_total") + F("penalty_total") + F("adjustment_total")),
                collected=Sum("paid_total"),
                pending=Sum(DUE),
                count=Count("pk"),
            )
            .order_by("-period", "society_id")
        )
        rows = [
            {"societyId": row["society_id"], "month": f"{row['period']:%Y-%m}", "billed": row["billed"],
             "collected": row["collected"], "pending": row["pending"], "bills": row["count"]}
            for row in found
        ]
        return self._respond(societies, rows, ("billed", "collected", "pending"))

    @staticmethod
    def _societies(params: SummaryRequest, scope: TenantScope) -> dict:
        ids = scope.society_ids
        if params.society_id:
            if params.society_id not in ids:
                raise Http404
            ids = {params.society_id}
        return Society.objects.select_related("organization").in_bulk(ids)

    @staticmethod
    def _bills(params: SummaryRequest, society_ids):
        """Live bills, by the month billed for."""
        bills = Bill.objects.filter(society_id__in=society_ids).exclude(status=Bill.Status.CANCELLED)
        if params.from_date:
            bills = bills.filter(period__gte=params.from_date.replace(day=1))
        if params.to_date:
            bills = bills.filter(period__lte=params.to_date)
        return bills

    def _respond(self, societies: dict, rows: list, amounts: tuple) -> Response:
        totals: dict = {}
        for row in rows:
            row["currency"] = currency_of(societies[row["societyId"]])
            total = totals.setdefault(row["currency"], dict.fromkeys(amounts, ZERO))
            for name in amounts:
                total[name] += row[name]
        for row in rows:
            row.update({name: f"{row[name]:.2f}" for name in amounts})
        summed = [
            {"currency": code, **{name: f"{value:.2f}" for name, value in total.items()}}
            for code, total in sorted(totals.items())
        ]
        return success_response(self.data_get, {"rows": rows, "totals": summed})
