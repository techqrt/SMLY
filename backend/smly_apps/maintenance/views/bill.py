"""Bills, monthly generation, late fees, adjustments and cancellation."""
import datetime as dt
import hashlib
import json

from django.db import transaction
from django.db.models import F
from django.utils import timezone
from django.http import Http404, HttpResponse
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.amenities.models import HELD, AmenityBooking
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.models import Fund
from smly_apps.finance.views.common import money_rows
from smly_apps.maintenance.notices import bill_issued
from smly_apps.maintenance.access import resident_bills
from smly_apps.maintenance.billing import (
    EARLIEST,
    add_months,
    apply_late_fees,
    check_due_date,
    generate,
    month_start,
    next_number,
)
from smly_apps.maintenance.dataclasses.request import (
    AdjustmentRequest,
    CancelMonthRequest,
    CreateBillRequest,
    GenerateRequest,
    ReasonRequest,
)
from smly_apps.maintenance.models import (
    Bill,
    BillAdjustment,
    BillLine,
    BillPenalty,
    ChargeCategory,
    MaintenancePlan,
    PlanCharge,
)
from smly_apps.maintenance.pdf import bill_pdf
from smly_apps.maintenance.tasks import apply_due_late_fees
from smly_apps.maintenance.views.common import (
    ADJUSTMENT_COLUMNS,
    BILL_COLUMNS,
    PENALTY_COLUMNS,
    bill_detail,
    bill_rows,
    find,
    lock_bill,
)
from smly_apps.organizations.dates import today
from smly_apps.organizations.settings_registry import currency_of
from smly_apps.units.models import Flat
from smly_apps.units.views.common import lock_society


def pdf_response(content: bytes, name: str) -> HttpResponse:
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{name}.pdf"'
    return response


def viewable_or_own(scope: TenantScope, user, permission: str, bill_id: int) -> Bill:
    """For staff holding the permission where the bill is, and for residents who may see it."""
    bill = Bill.objects.filter(pk=bill_id, society_id__in=scope.society_ids).first()
    if bill is None:
        raise Http404
    if bill.society_id not in scope.restrict_to_permissions((permission,)).society_ids:
        if not resident_bills(scope, user).filter(pk=bill.pk).exists():
            raise Http404
    return bill


class BillView:
    data_get = "Data fetched successfully"
    data_create = "Bill created successfully"
    data_update = "Bill updated successfully"
    data_cancel = "Bill cancelled"
    data_cancel_month = "Unpaid bills cancelled"
    data_repeat = "This bill was already created"
    data_generate = "Bills generated"
    data_preview = "Nothing was created"
    data_fees = "Late fees brought up to date"
    data_adjust = "Adjustment recorded"

    def get_all_extract(self, params: GetAll, queryset) -> Response:
        queryset = apply_list_params(queryset.order_by("-period", "-pk"), params, date_field="period")
        rows, meta = paginate(queryset.values(*BILL_COLUMNS), params)
        return success_response(self.data_get, {"data": bill_rows(rows, params.values), **meta})

    def get_extract(self, scope: TenantScope, bill_id: int) -> Response:
        return success_response(self.data_get, bill_detail(find(Bill, scope, bill_id)))

    def my_dues_extract(self, scope: TenantScope, user) -> Response:
        queryset = resident_bills(scope, user).filter(status__in=(Bill.Status.UNPAID, Bill.Status.PART_PAID))
        bills = bill_rows(list(queryset.order_by("due_date", "pk").values(*BILL_COLUMNS)))
        totals: dict = {}
        for bill in queryset.select_related("society__organization"):
            code = currency_of(bill.society)
            totals[code] = totals.get(code, 0) + bill.due
        data = [{"currency": code, "amountDue": f"{amount:.2f}"} for code, amount in sorted(totals.items())]
        return success_response(self.data_get, {"totals": data, "bills": bills})

    def create_extract(self, params: CreateBillRequest, key: str, scope: TenantScope, actor) -> Response:
        if not key or len(key) > 80:
            raise ValidationError({"Idempotency-Key": "Send this header, at most 80 characters"})
        lines = [[line["category_id"], f"{line['amount']:.2f}", line["description"]] for line in params.lines]
        sent = [params.flat_id, params.fund_id, lines, str(params.period), str(params.due_date), params.notes]
        digest = hashlib.sha256(json.dumps(sent).encode()).hexdigest()
        flat = find(Flat, scope, params.flat_id)
        with transaction.atomic():
            society = lock_society(scope, flat.society_id)
            flat = find(Flat, scope, params.flat_id)
            earlier = Bill.objects.filter(society=society, idempotency_key=key).first()
            if earlier:
                if earlier.request_hash != digest:
                    raise Conflict(Constants.bill_key_reused)
                if earlier.status == Bill.Status.CANCELLED:
                    raise Conflict(Constants.bill_key_cancelled)
                return success_response(self.data_repeat, bill_detail(earlier))
            if params.period and params.period < EARLIEST:
                raise ValidationError({"period": "Give a month from 2000 onwards"})
            if params.due_date:
                check_due_date(society, params.due_date)
            bill = self.add(
                society, flat, params.fund_id, params.lines, actor,
                period=params.period, due_date=params.due_date, notes=params.notes,
            )
            Bill.objects.filter(pk=bill.pk).update(idempotency_key=key, request_hash=digest)
        return success_response(self.data_create, bill_detail(bill), status.HTTP_201_CREATED)

    def add(self, society, flat, fund_id: int, lines: list, actor, period=None, due_date=None, notes="") -> Bill:
        """One bill for one flat. Call inside a transaction that holds the society lock."""
        if not flat.is_active:
            raise Conflict(Constants.flat_inactive)
        fund = Fund.objects.filter(pk=fund_id, society=society).first()
        if fund is None:
            raise Http404
        if not fund.is_active:
            raise Conflict(Constants.fund_inactive)
        category_ids = {line["category_id"] for line in lines}
        categories = ChargeCategory.objects.filter(pk__in=category_ids, society=society).in_bulk()
        if len(categories) != len(category_ids):
            raise Http404
        if not all(category.is_active for category in categories.values()):
            raise Conflict(Constants.category_inactive)
        now = today(society)
        period = month_start(period or now)
        if period > add_months(month_start(now), 1):
            raise ValidationError({"period": "At most one month ahead"})
        bill = Bill.objects.create(
            society=society, number=next_number(society), flat=flat, fund=fund, period=period,
            issue_date=now, due_date=due_date or now + dt.timedelta(days=15),
            charges_total=sum(line["amount"] for line in lines), notes=notes, created_by=actor,
        )
        for line in lines:
            category = categories[line["category_id"]]
            BillLine.objects.create(
                society=society, bill=bill, category=category,
                description=line["description"] or category.name, basis=PlanCharge.Basis.PER_FLAT,
                rate=line["amount"], quantity=1, amount=line["amount"],
            )
        self._audit("bill_created", bill, actor, new={"number": bill.number, "total": bill.total})
        bill_issued(bill)
        return bill

    def update_extract(self, changes: dict, scope: TenantScope, actor, bill_id: int) -> Response:
        with transaction.atomic():
            bill = lock_bill(scope, bill_id)
            self._open(bill)
            if "due_date" in changes and changes["due_date"] < bill.issue_date:
                raise ValidationError({"due_date": "Not before the bill was issued"})
            if "due_date" in changes:
                check_due_date(bill.society, changes["due_date"])
            old = {field: getattr(bill, field) for field, value in changes.items() if getattr(bill, field) != value}
            if old:
                for field in old:
                    setattr(bill, field, changes[field])
                self._audit("bill_updated", bill, actor, old=old, new={field: changes[field] for field in old})
                apply_late_fees(bill, today(bill.society), actor)
        return success_response(self.data_update, bill_detail(bill))

    def cancel_extract(self, params: ReasonRequest, scope: TenantScope, actor, bill_id: int) -> Response:
        with transaction.atomic():
            bill = lock_bill(scope, bill_id)
            self._open(bill)
            if self.has_money(bill):
                raise Conflict(Constants.bill_has_payments)
            upcoming = AmenityBooking.objects.filter(bill=bill, status__in=HELD, starts_at__gt=timezone.now())
            if upcoming.exists():
                raise Conflict(Constants.bill_for_booking)
            self.cancel(bill, params.reason, actor)
        return success_response(self.data_cancel, bill_detail(bill))

    def cancel_month_extract(self, params: CancelMonthRequest, scope: TenantScope, actor) -> Response:
        """For a plan billed wrongly: every bill with no money on it goes, the rest are counted."""
        plan = find(MaintenancePlan, scope, params.plan_id)
        with transaction.atomic():
            lock_society(scope, plan.society_id)
            bills = (
                Bill.objects.filter(plan=plan, period=params.month)
                .exclude(status=Bill.Status.CANCELLED)
                .select_for_update(no_key=True)
                .order_by("pk")
            )
            cancelled = kept = 0
            for bill in bills:
                if self.has_money(bill):
                    kept += 1
                    continue
                self.cancel(bill, params.reason, actor)
                cancelled += 1
        data = {"month": f"{params.month:%Y-%m}", "cancelled": cancelled, "keptWithPayments": kept}
        return success_response(self.data_cancel_month, data)

    @staticmethod
    def has_money(bill: Bill) -> bool:
        return bill.payments.filter(reversed_at__isnull=True, refunded_amount__lt=F("amount")).exists()

    def write_off(self, bill: Bill, reason: str, actor) -> None:
        """A locked, open bill: what is still due is no longer asked for."""
        adjustment = BillAdjustment.objects.create(
            society=bill.society, bill=bill, amount=-bill.due, kind=BillAdjustment.Kind.CORRECTION,
            reason=reason, created_by=actor,
        )
        bill.adjustment_total += adjustment.amount
        bill.refresh_status()
        bill.save(update_fields=["adjustment_total", "status", "updated_at"])
        self._audit("bill_adjusted", bill, actor, new={"amount": adjustment.amount, "reason": reason})

    def cancel(self, bill: Bill, reason: str, actor) -> None:
        """A locked, open bill on which no money has been taken."""
        old = bill.status
        bill.status = Bill.Status.CANCELLED
        bill.save(update_fields=["status", "updated_at"])
        self._audit(
            "bill_cancelled", bill, actor,
            old={"status": old}, new={"status": bill.status, "reason": reason},
        )

    def generate_extract(self, params: GenerateRequest, scope: TenantScope, actor) -> Response:
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            current = month_start(today(society))
            if params.month not in (current, add_months(current, 1)):
                raise ValidationError({"month": "Only this month or the next one"})
            plans = MaintenancePlan.objects.filter(society=society)
            if params.plan_id:
                plan = plans.filter(pk=params.plan_id).first()
                if plan is None:
                    raise Http404
                if not plan.is_active:
                    raise Conflict(Constants.plan_inactive)
                plans = plans.filter(pk=plan.pk)
            plans = list(plans.filter(is_active=True).select_related("fund").order_by("pk"))
            if not all(plan.fund.is_active for plan in plans):
                raise Conflict(Constants.fund_inactive)
            result = generate(
                society, plans, params.month, actor,
                dry_run=params.dry_run, rebill_cancelled=params.rebill_cancelled,
            )
        data = {
            "month": f"{params.month:%Y-%m}",
            "dryRun": params.dry_run,
            **result,
            "total": f"{result['total']:.2f}",
        }
        if params.dry_run or not result["created"]:
            return success_response(self.data_preview, data)
        return success_response(self.data_generate, data, status.HTTP_201_CREATED)

    def calculate_extract(self, society_id: int, scope: TenantScope) -> Response:
        if society_id not in scope.society_ids:
            raise Http404
        return success_response(self.data_fees, apply_due_late_fees([society_id]))

    def adjust_extract(self, params: AdjustmentRequest, scope: TenantScope, actor) -> Response:
        with transaction.atomic():
            bill = lock_bill(scope, params.bill_id)
            self._open(bill)
            if params.kind == BillAdjustment.Kind.LATE_FEE_WAIVER:
                waived = -sum(a.amount for a in bill.adjustments.filter(kind=params.kind))
                if waived - params.amount > bill.penalty_total:
                    raise Conflict(Constants.over_waiver)
            if bill.due + params.amount < 0:
                raise Conflict(Constants.over_adjustment)
            adjustment = BillAdjustment.objects.create(
                society=bill.society, bill=bill, amount=params.amount, kind=params.kind,
                reason=params.reason, created_by=actor,
            )
            bill.adjustment_total += params.amount
            record_audit(
                action="bill_adjusted", entity=adjustment, actor=actor,
                organization_id=bill.organization_id, society_id=bill.society_id,
                new_values={"bill_id": bill.pk, "amount": params.amount, "kind": params.kind,
                            "reason": params.reason},
            )
            apply_late_fees(bill, today(bill.society), actor)
        return success_response(self.data_adjust, bill_detail(bill), status.HTTP_201_CREATED)

    def penalties_extract(self, params: GetAll, scope: TenantScope) -> Response:
        return self._list(params, BillPenalty.objects.for_scope(scope), PENALTY_COLUMNS, "applied_on")

    def adjustments_extract(self, params: GetAll, scope: TenantScope) -> Response:
        return self._list(params, BillAdjustment.objects.for_scope(scope), ADJUSTMENT_COLUMNS, "created_at")

    def receipt_extract(self, scope: TenantScope, user, permission: str, bill_id: int) -> HttpResponse:
        bill = viewable_or_own(scope, user, permission, bill_id)
        return pdf_response(bill_pdf(bill), f"bill-{bill.number}")

    def _list(self, params: GetAll, queryset, columns: dict, date_field: str) -> Response:
        queryset = apply_list_params(queryset.order_by("-pk"), params, date_field=date_field)
        rows, meta = paginate(queryset.values(*columns), params)
        return success_response(self.data_get, {"data": money_rows(rows, columns, params.values), **meta})

    @staticmethod
    def _open(bill: Bill) -> None:
        if bill.status == Bill.Status.CANCELLED:
            raise Conflict(Constants.bill_cancelled)

    @staticmethod
    def _audit(action: str, bill: Bill, actor, new: dict, old: dict | None = None) -> None:
        record_audit(
            action=action, entity=bill, actor=actor, old_values=old, new_values=new,
            organization_id=bill.organization_id, society_id=bill.society_id,
        )
