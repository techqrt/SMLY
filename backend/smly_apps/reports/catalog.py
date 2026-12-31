"""The reports. Each is built once and read by the screen and by every export.

Values are kept as `str`, `int`, `Decimal` or `date` so each format can show them its own way.
Reports name people and flats; they never carry phone numbers, email addresses or identity details.
"""
import datetime as dt
from collections.abc import Callable
from dataclasses import dataclass, field
from decimal import Decimal

from django.db.models import Avg, Count, Q, QuerySet, Sum

from smly_apps.amenities.models import AmenityBooking
from smly_apps.attendance.models import StaffAttendance
from smly_apps.complaints.models import Complaint
from smly_apps.finance.models import Expense, Income
from smly_apps.finance.views.reports import KINDS, monthly_flow
from smly_apps.gate_operations.models import Delivery, VehicleEntry
from smly_apps.maintenance.billing import month_start
from smly_apps.maintenance.models import Bill
from smly_apps.organizations.dates import today, zone_of
from smly_apps.organizations.settings_registry import currency_of
from smly_apps.reports.figures import ZERO, financial, flat_counts
from smly_apps.residents.models import Occupancy
from smly_apps.security.models import GuardShift, HandoverReport, Incident
from smly_apps.service_providers.models import ProviderInvoice, ServiceBooking, ServiceProvider, ServiceReview
from smly_apps.units.models import Flat
from smly_apps.visitors.models import Visit
from smly_apps.work_orders.models import WorkOrder


@dataclass
class Report:
    title: str
    columns: tuple
    """(key, heading, relative width)"""
    rows: QuerySet | list
    row: Callable = tuple
    """Turns one of `rows` into values in column order."""
    summary: list = field(default_factory=list)
    """(key, label, value)"""
    as_on: dt.date | None = None
    """Set for a report of how things stand, which no period changes."""


@dataclass(frozen=True)
class Period:
    society: object
    start: dt.date
    end: dt.date
    building_id: int | None = None

    @property
    def moments(self) -> tuple:
        """From the start of the first day to the start of the day after the last, local time."""
        zone = zone_of(self.society)
        return (
            dt.datetime.combine(self.start, dt.time.min, zone),
            dt.datetime.combine(self.end + dt.timedelta(days=1), dt.time.min, zone),
        )

    def during(self, name: str) -> dict:
        first, after = self.moments
        return {f"{name}__gte": first, f"{name}__lt": after}

    def dated(self, name: str) -> dict:
        return {f"{name}__gte": self.start, f"{name}__lte": self.end}

    def local(self, value: dt.datetime | None) -> str:
        return value.astimezone(zone_of(self.society)).strftime("%Y-%m-%d %H:%M") if value else ""


def _flat(flat) -> str:
    if flat is None:
        return ""
    return " ".join(part for part in (flat.building.name, flat.wing and flat.wing.name, flat.number) if part)


def _flat_paths(prefix: str = "flat") -> tuple:
    return f"{prefix}__building", f"{prefix}__wing"


def _by(queryset, name: str) -> list:
    """Counts per value of a field, for a summary."""
    found = queryset.values(name).annotate(count=Count("pk")).order_by(name)
    return [(f"{name}_{row[name]}", str(row[name]).replace("_", " "), row["count"]) for row in found]


def _period_label(month: dt.date, group_by: str) -> str:
    if group_by == "year":
        return f"{month:%Y}"
    if group_by == "quarter":
        return f"{month:%Y}-Q{(month.month - 1) // 3 + 1}"
    return f"{month:%Y-%m}"


def financial_report(period: Period, group_by: str = "month") -> Report:
    """Money in and out from the ledger. Refunds and expenses are negative, as in cash flow."""
    pk = period.society.pk
    names = tuple(KINDS.values())
    grouped: dict = {}
    for month, values in sorted(monthly_flow([pk], period.start, period.end).get(pk, {}).items()):
        total = grouped.setdefault(_period_label(month, group_by), dict.fromkeys(names, ZERO))
        for name in names:
            total[name] += values[name]
    headings = ("Opening", "Collections", "Other income", "Refunds", "Expenses")
    totals = {name: sum((row[name] for row in grouped.values()), ZERO) for name in names}
    return Report(
        title="Financial report",
        columns=(
            ("period", "Period", 2),
            *((name, heading, 2) for name, heading in zip(names, headings, strict=True)),
            ("net", "Net", 2),
        ),
        rows=[(label, *(row[n] for n in names), sum(row.values(), ZERO)) for label, row in grouped.items()],
        summary=[
            *((name, heading, totals[name]) for name, heading in zip(names, headings, strict=True)),
            ("net", "Net", sum(totals.values(), ZERO)),
        ],
    )


def maintenance_report(period: Period, group_by: str = "month") -> Report:
    """Bills for the months touched by the period, and what has been received against them."""
    bills = Bill.objects.filter(
        society=period.society, period__gte=month_start(period.start), period__lte=period.end
    )
    sums = bills.exclude(status=Bill.Status.CANCELLED).aggregate(
        charges=Sum("charges_total"), penalties=Sum("penalty_total"),
        adjustments=Sum("adjustment_total"), paid=Sum("paid_total"),
    )
    billed = sum((sums[name] or ZERO for name in ("charges", "penalties", "adjustments")), ZERO)
    paid = sums["paid"] or ZERO

    def row(bill):
        due = ZERO if bill.status == Bill.Status.CANCELLED else bill.due
        return (
            bill.number, _flat(bill.flat), f"{bill.period:%Y-%m}", bill.issue_date, bill.due_date,
            bill.total, bill.paid_total, due, bill.status.replace("_", " "),
        )

    return Report(
        title="Maintenance collection report",
        columns=(
            ("number", "Bill", 1), ("flat", "Flat", 2), ("month", "Month", 1), ("issued", "Issued", 1.5),
            ("dueDate", "Due date", 1.5), ("total", "Total", 1.5), ("paid", "Paid", 1.5), ("due", "Due", 1.5),
            ("status", "Status", 1.5),
        ),
        rows=bills.select_related(*_flat_paths()).order_by("period", "number"),
        row=row,
        summary=[
            ("billed", "Billed", billed), ("collected", "Collected", paid),
            ("outstanding", "Outstanding", billed - paid),
            ("collectionPercent", "Collection efficiency %",
             (paid * 100 / billed).quantize(ZERO) if billed else ""),
        ],
    )


def expense_report(period: Period, group_by: str = "month") -> Report:
    """Approved expenses only: the ones where money left."""
    expenses = Expense.objects.filter(
        society=period.society, status=Expense.Status.APPROVED, **period.dated("expense_date")
    )
    by_category = expenses.values("category__name").annotate(total=Sum("amount")).order_by("category__name")
    return Report(
        title="Expense report",
        columns=(
            ("number", "Number", 1), ("date", "Date", 1.5), ("category", "Category", 2), ("fund", "Fund", 2),
            ("vendor", "Vendor", 2), ("description", "Description", 4), ("method", "Method", 1.5),
            ("amount", "Amount", 1.5),
        ),
        rows=expenses.select_related("category", "fund").order_by("expense_date", "number"),
        row=lambda e: (
            e.number, e.expense_date, e.category.name, e.fund.name, e.vendor, e.description,
            e.get_method_display(), e.amount,
        ),
        summary=[
            ("total", "Total", expenses.aggregate(total=Sum("amount"))["total"] or ZERO),
            *(("category", row["category__name"], row["total"]) for row in by_category),
        ],
    )


def income_report(period: Period, group_by: str = "month") -> Report:
    """Income entered by hand. Maintenance collections are in the maintenance and financial reports."""
    income = Income.objects.filter(
        society=period.society, cancelled_at__isnull=True, **period.dated("received_on")
    )
    return Report(
        title="Income report",
        columns=(
            ("number", "Number", 1), ("date", "Date", 1.5), ("source", "Source", 3), ("receivedFrom", "From", 2),
            ("fund", "Fund", 2), ("method", "Method", 1.5), ("amount", "Amount", 1.5),
        ),
        rows=income.select_related("fund").order_by("received_on", "number"),
        row=lambda i: (
            i.number, i.received_on, i.source, i.received_from, i.fund.name, i.get_method_display(), i.amount,
        ),
        summary=[("total", "Total", income.aggregate(total=Sum("amount"))["total"] or ZERO)],
    )


def occupancy_report(period: Period, group_by: str = "month") -> Report:
    """Who is in each flat now; the period does not change it."""
    society = period.society
    names: dict = {}
    current = Occupancy.objects.filter(society=society, end_date__isnull=True, resident__is_active=True)
    flats = Flat.objects.filter(society=society, is_active=True)
    if period.building_id:
        current = current.filter(flat__building_id=period.building_id)
        flats = flats.filter(building_id=period.building_id)
    for row in current.order_by("entered_name", "pk"):
        names.setdefault(row.flat_id, {}).setdefault(row.relation, []).append(row)

    def row(flat):
        here = names.get(flat.pk, {})
        owners, tenants = here.get("owner", []), here.get("tenant", [])
        if tenants:
            state = "rented"
        elif any(owner.lives_here for owner in owners):
            state = "owner occupied"
        else:
            state = "vacant"
        return (
            _flat(flat), flat.flat_type, state, ", ".join(o.entered_name for o in owners),
            ", ".join(t.entered_name for t in tenants),
        )

    counts = flat_counts({society.pk: society}, period.building_id)[society.pk]
    labels = {"total": "Flats", "ownerOccupied": "Owner occupied", "rented": "Rented", "vacant": "Vacant"}
    return Report(
        title="Occupancy report",
        columns=(
            ("flat", "Flat", 2), ("type", "Type", 1), ("status", "Status", 2), ("owners", "Owners", 3),
            ("tenants", "Tenants", 3),
        ),
        rows=flats.select_related("building", "wing")
        .order_by("building__name", "wing__name", "number", "pk"),
        row=row,
        summary=[(key, label, counts[key]) for key, label in labels.items()],
        as_on=today(society),
    )


def visitor_report(period: Period, group_by: str = "month") -> Report:
    society = period.society
    visits = Visit.objects.filter(society=society, **period.during("created_at"))
    during = {"society": society, **period.during("created_at")}
    return Report(
        title="Visitor report",
        columns=(
            ("registered", "Registered", 2), ("name", "Visitor", 2), ("flat", "Flat", 2),
            ("purpose", "Purpose", 3), ("people", "People", 1), ("status", "Status", 1.5),
            ("checkedIn", "In", 2), ("checkedOut", "Out", 2),
        ),
        rows=visits.select_related(*_flat_paths()).order_by("created_at", "pk"),
        row=lambda v: (
            period.local(v.created_at), v.name, _flat(v.flat), v.purpose, v.people,
            v.status.replace("_", " "), period.local(v.checked_in_at), period.local(v.checked_out_at),
        ),
        summary=[
            ("visits", "Visits", visits.count()),
            *_by(visits, "status"),
            ("deliveries", "Deliveries", Delivery.objects.filter(**during).count()),
            ("vehicles", "Vehicle entries", VehicleEntry.objects.filter(**during).count()),
        ],
    )


def complaint_report(period: Period, group_by: str = "month") -> Report:
    complaints = Complaint.objects.filter(society=period.society, **period.during("created_at"))
    rating = complaints.aggregate(value=Avg("rating"))["value"]

    def assigned(complaint) -> str:
        if complaint.assigned_staff:
            return complaint.assigned_staff.name
        return complaint.assigned_provider.business_name if complaint.assigned_provider else ""

    return Report(
        title="Complaint report",
        columns=(
            ("number", "Number", 1), ("raised", "Raised", 2), ("flat", "Flat or place", 2),
            ("category", "Category", 2), ("title", "Title", 3), ("priority", "Priority", 1),
            ("status", "Status", 1.5), ("assignedTo", "Assigned to", 2), ("completed", "Completed", 2),
            ("rating", "Rating", 1),
        ),
        rows=complaints.select_related(
            "category", "assigned_staff", "assigned_provider", *_flat_paths()
        ).order_by("number"),
        row=lambda c: (
            c.number, period.local(c.created_at), _flat(c.flat) if c.flat else c.place, c.category.name,
            c.title, c.priority, c.status.replace("_", " "), assigned(c), period.local(c.completed_at),
            c.rating or "",
        ),
        summary=[
            ("complaints", "Complaints", complaints.count()),
            *_by(complaints, "status"),
            ("averageRating", "Average rating", "" if rating is None else Decimal(rating).quantize(ZERO)),
        ],
    )


def provider_report(period: Period, group_by: str = "month") -> Report:
    society = period.society
    raised = period.during("created_at")

    def per_provider(queryset, path: str = "provider_id", **figures) -> dict:
        return {row[path]: row for row in queryset.values(path).annotate(**figures)}

    bookings = per_provider(
        ServiceBooking.objects.filter(society=society, **raised),
        total=Count("pk"),
        done=Count("pk", filter=Q(status=ServiceBooking.Status.COMPLETED)),
        declined=Count("pk", filter=Q(status=ServiceBooking.Status.DECLINED)),
    )
    ratings = per_provider(
        ServiceReview.objects.filter(society=society, hidden_at__isnull=True, **raised),
        "booking__provider_id", value=Avg("rating"),
    )
    invoices = per_provider(
        ProviderInvoice.objects.filter(society=society, **period.dated("invoice_date"))
        .exclude(status=ProviderInvoice.Status.CANCELLED),
        total=Sum("amount"),
    )
    complaints = per_provider(
        Complaint.objects.filter(society=society, assigned_provider__isnull=False, **raised),
        "assigned_provider_id", total=Count("pk"),
    )
    orders = per_provider(
        WorkOrder.objects.filter(society=society, assigned_provider__isnull=False, **raised),
        "assigned_provider_id", total=Count("pk"),
    )

    def row(provider):
        booked = bookings.get(provider.pk, {})
        rating = ratings.get(provider.pk, {}).get("value")
        return (
            provider.business_name, "active" if provider.is_active else "inactive",
            booked.get("total", 0), booked.get("done", 0), booked.get("declined", 0),
            "" if rating is None else Decimal(rating).quantize(ZERO),
            complaints.get(provider.pk, {}).get("total", 0), orders.get(provider.pk, {}).get("total", 0),
            invoices.get(provider.pk, {}).get("total") or ZERO,
        )

    return Report(
        title="Service provider report",
        columns=(
            ("provider", "Provider", 3), ("state", "State", 1), ("bookings", "Bookings", 1),
            ("completed", "Completed", 1), ("declined", "Declined", 1), ("rating", "Rating", 1),
            ("complaints", "Complaints", 1), ("workOrders", "Work orders", 1), ("invoiced", "Invoiced", 1.5),
        ),
        rows=ServiceProvider.objects.filter(society=society).order_by("business_name", "pk"),
        row=row,
        summary=[("invoiced", "Invoiced", sum((r["total"] for r in invoices.values()), ZERO))],
    )


def security_report(period: Period, group_by: str = "month") -> Report:
    society = period.society
    incidents = Incident.objects.filter(society=society, **period.during("occurred_at"))
    return Report(
        title="Security activity report",
        columns=(
            ("number", "Number", 1), ("occurred", "Occurred", 2), ("kind", "Kind", 1.5), ("title", "Title", 3),
            ("place", "Place", 2), ("gate", "Gate", 1.5), ("status", "Status", 1), ("resolved", "Resolved", 2),
        ),
        rows=incidents.select_related("gate").order_by("occurred_at", "number"),
        row=lambda i: (
            i.number, period.local(i.occurred_at), i.kind, i.title, i.place, i.gate.name if i.gate else "",
            i.status, period.local(i.resolved_at),
        ),
        summary=[
            ("incidents", "Incidents", incidents.count()),
            *_by(incidents, "kind"),
            ("handovers", "Shift handovers",
             HandoverReport.objects.filter(society=society, **period.during("created_at")).count()),
            ("visits", "Visits", Visit.objects.filter(society=society, **period.during("created_at")).count()),
        ],
    )


def attendance_report(period: Period, group_by: str = "month") -> Report:
    """Guards from their shifts, other staff from the attendance the gate records."""
    shifts = GuardShift.objects.filter(
        society=period.society, cancelled_at__isnull=True, **period.during("starts_at")
    )
    stays = StaffAttendance.objects.filter(
        society=period.society, cancelled_at__isnull=True, **period.dated("day")
    )
    now = dt.datetime.now(dt.UTC)

    def state(shift) -> str:
        if shift.checked_in_at:
            return "present"
        return "absent" if shift.ends_at <= now else "not checked in"

    rows = [
        (
            s.staff.name, s.gate.name, period.local(s.starts_at), period.local(s.ends_at),
            period.local(s.checked_in_at), period.local(s.checked_out_at), state(s),
        )
        for s in shifts.select_related("staff", "gate").order_by("starts_at", "pk")
    ]
    rows += [
        (a.staff.name, "", "", "", period.local(a.in_at), period.local(a.out_at), "present")
        for a in stays.select_related("staff").order_by("in_at", "pk")
    ]
    return Report(
        title="Staff attendance report",
        columns=(
            ("name", "Name", 3), ("gate", "Gate", 2), ("starts", "Shift from", 2), ("ends", "Shift to", 2),
            ("checkedIn", "Checked in", 2), ("checkedOut", "Checked out", 2), ("attendance", "Attendance", 1.5),
        ),
        rows=rows,
        summary=[
            ("shifts", "Guard shifts", shifts.count()),
            ("present", "Guard shifts attended", shifts.filter(checked_in_at__isnull=False).count()),
            ("absent", "Guard shifts missed", shifts.filter(checked_in_at__isnull=True, ends_at__lte=now).count()),
            ("staffDays", "Other staff days present", stays.values("staff_id", "day").distinct().count()),
        ],
    )


def amenity_report(period: Period, group_by: str = "month") -> Report:
    bookings = AmenityBooking.objects.filter(society=period.society, **period.during("starts_at"))
    used = bookings.filter(status=AmenityBooking.Status.APPROVED)
    per_amenity = used.values("amenity__name").annotate(count=Count("pk")).order_by("amenity__name")
    return Report(
        title="Amenity usage report",
        columns=(
            ("amenity", "Amenity", 3), ("flat", "Flat", 2), ("starts", "From", 2), ("ends", "To", 2),
            ("status", "Status", 1.5), ("fee", "Fee", 1.5),
        ),
        rows=bookings.select_related("amenity", *_flat_paths()).order_by("starts_at", "pk"),
        row=lambda b: (
            b.amenity.name, _flat(b.flat), period.local(b.starts_at), period.local(b.ends_at), b.status, b.fee,
        ),
        summary=[
            ("bookings", "Bookings", bookings.count()),
            *_by(bookings, "status"),
            ("fees", "Fees of approved bookings", used.aggregate(total=Sum("fee"))["total"] or ZERO),
            *(("approved", f"Approved: {row['amenity__name']}", row["count"]) for row in per_amenity),
        ],
    )


REPORTS = {
    "financial": financial_report,
    "maintenance": maintenance_report,
    "expenses": expense_report,
    "income": income_report,
    "occupancy": occupancy_report,
    "visitors": visitor_report,
    "complaints": complaint_report,
    "service-providers": provider_report,
    "security": security_report,
    "staff-attendance": attendance_report,
    "amenities": amenity_report,
}
CONSOLIDATED = "consolidated"


def consolidated_report(societies: dict, start: dt.date | None, end: dt.date | None) -> Report:
    """One row per society for RWP. Money is totalled per currency, never across.

    A deactivated society keeps its row but is left out of the totals. Each row says its own dates
    and timezone, because "this month" can differ between societies."""
    rows, totals = [], {}
    dues = financial(societies)
    for pk, society in sorted(societies.items(), key=lambda item: (item[1].name, item[0])):
        last = end or today(society)
        period = Period(society, start or month_start(last), last)
        money = {name: ZERO for name in KINDS.values()}
        for values in monthly_flow([pk], period.start, period.end).get(pk, {}).values():
            for name in money:
                money[name] += values[name]
        figures = maintenance_report(period).summary
        billed, collected = figures[0][2], figures[1][2]
        currency = currency_of(society)
        row = {
            "Collections": money["collections"] + money["refunds"],
            "Other income": money["otherIncome"],
            "Expenses": -money["expenses"],
            "Billed": billed,
            "Collected on those bills": collected,
            "Outstanding dues": Decimal(dues[pk]["outstandingDues"]),
        }
        if society.is_active:
            total = totals.setdefault(currency, dict.fromkeys(row, ZERO))
            for name, value in row.items():
                total[name] += value
        during = {"society_id": pk, **period.during("created_at")}
        rows.append(
            (
                society.name, "active" if society.is_active else "inactive", currency,
                period.start, period.end, zone_of(society).key, *row.values(), Complaint.objects.filter(**during).count(),
                Visit.objects.filter(**during).count(),
            )
        )
    return Report(
        title="Consolidated report",
        columns=(
            ("society", "Society", 3), ("state", "State", 1), ("currency", "Currency", 1),
            ("fromDate", "From", 1.5), ("toDate", "To", 1.5), ("timezone", "Timezone", 2),
            ("collections", "Collections", 1.5),
            ("otherIncome", "Other income", 1.5), ("expenses", "Expenses", 1.5), ("billed", "Billed", 1.5),
            ("collectedOnBills", "Collected on those bills", 1.5), ("outstandingDues", "Outstanding dues", 1.5),
            ("complaints", "Complaints", 1), ("visitors", "Visitors", 1),
        ),
        rows=rows,
        summary=[
            (f"{currency}:{name}", f"{name} ({currency})", value)
            for currency, total in sorted(totals.items())
            for name, value in total.items()
        ],
    )
