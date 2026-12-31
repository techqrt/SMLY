"""Dashboard figures for several societies at once. Nothing is stored.

Every function takes {id: society} and returns {id: figures}. "Today" and "this month" are the
society's own. Money follows the finance dashboard, so the two agree.
"""
import datetime as dt
from collections import defaultdict
from decimal import Decimal

from django.db.models import Count, F, Q, Sum

from smly_apps.amenities.models import AmenityBooking
from smly_apps.complaints.models import Complaint
from smly_apps.complaints.views.complaints import OPEN as OPEN_COMPLAINTS
from smly_apps.finance.models import Expense, Fund
from smly_apps.finance.views.reports import DUE, monthly_flow
from smly_apps.maintenance.billing import add_months, month_start
from smly_apps.maintenance.models import Bill
from smly_apps.organizations.dates import today, zone_of
from smly_apps.organizations.settings_registry import currency_of
from smly_apps.payments.models import GatewayTransaction
from smly_apps.residents.models import Occupancy
from smly_apps.security.models import GuardShift, Incident
from smly_apps.service_providers.models import ServiceProvider
from smly_apps.staff.models import Staff
from smly_apps.units.models import Flat
from smly_apps.visitors.expiry import waiting as waiting_visits
from smly_apps.visitors.models import Visit
from smly_apps.work_orders.models import WorkOrder

ZERO = Decimal("0.00")
MONTHS = 6
RECENT_DAYS = 30
CLOSED_WORK = (WorkOrder.Status.COMPLETED, WorkOrder.Status.REJECTED, WorkOrder.Status.CANCELLED)


def text(value) -> str:
    return f"{value or ZERO:.2f}"


def _by_society(queryset, **figures) -> dict:
    return {row.pop("society_id"): row for row in queryset.values("society_id").annotate(**figures)}


def _counts(queryset) -> dict:
    found = _by_society(queryset, count=Count("pk"))
    return defaultdict(int, {pk: row["count"] for pk, row in found.items()})


def _split(queryset, field: str, choices) -> dict:
    """society: every choice: count."""
    result = defaultdict(lambda: dict.fromkeys(choices, 0))
    for row in queryset.values("society_id", field).annotate(count=Count("pk")):
        result[row["society_id"]][row[field]] = row["count"]
    return result


def _midnight(society, day: dt.date) -> dt.datetime:
    return dt.datetime.combine(day, dt.time.min, zone_of(society))


def _since(societies: dict, days: int) -> Q:
    """Rows created from the start of the day `days - 1` days ago."""
    query = Q(pk__in=[])
    for pk, society in societies.items():
        query |= Q(society_id=pk, created_at__gte=_midnight(society, today(society) - dt.timedelta(days=days - 1)))
    return query


def _current(societies: dict):
    return Occupancy.objects.filter(society_id__in=societies, end_date__isnull=True, resident__is_active=True)


def flat_counts(societies: dict, building_id: int | None = None) -> dict:
    """A flat is rented with a current tenant, else owner occupied with an owner living in it, else vacant."""
    active = Flat.objects.filter(society_id__in=societies, is_active=True)
    here = _current(societies).filter(flat__is_active=True)
    if building_id:
        active, here = active.filter(building_id=building_id), here.filter(flat__building_id=building_id)
    total = _counts(active)
    rented = here.filter(relation=Occupancy.Relation.TENANT)
    owned = here.filter(relation=Occupancy.Relation.OWNER, lives_here=True).exclude(
        flat_id__in=rented.values("flat_id")
    )
    rented_count = _by_society(rented, count=Count("flat_id", distinct=True))
    owned_count = _by_society(owned, count=Count("flat_id", distinct=True))
    result = {}
    for pk in societies:
        let = rented_count.get(pk, {}).get("count", 0)
        own = owned_count.get(pk, {}).get("count", 0)
        result[pk] = {"total": total[pk], "ownerOccupied": own, "rented": let, "vacant": total[pk] - own - let}
    return result


def operational(societies: dict) -> dict:
    flats = flat_counts(societies)
    residents = _by_society(_current(societies), count=Count("resident_id", distinct=True))
    open_complaints = _counts(Complaint.objects.filter(society_id__in=societies, status__in=OPEN_COMPLAINTS))
    open_work = _counts(WorkOrder.objects.filter(society_id__in=societies).exclude(status__in=CLOSED_WORK))
    visitors_today = _counts(Visit.objects.filter(_since(societies, 1)))
    visitors_waiting = _counts(Visit.objects.filter(waiting_visits(), society_id__in=societies))
    incidents = _counts(Incident.objects.filter(society_id__in=societies, status=Incident.Status.OPEN))
    on_duty = _counts(
        GuardShift.objects.filter(
            society_id__in=societies, cancelled_at__isnull=True, checked_in_at__isnull=False,
            checked_out_at__isnull=True, ends_at__gt=dt.datetime.now(dt.UTC),
        )
    )
    staff = _counts(Staff.objects.filter(society_id__in=societies, left_on__isnull=True))
    providers = _counts(ServiceProvider.objects.filter(society_id__in=societies, is_active=True))
    bookings = _counts(
        AmenityBooking.objects.filter(society_id__in=societies, status=AmenityBooking.Status.PENDING)
    )
    return {
        pk: {
            "flats": flats[pk],
            "residents": residents.get(pk, {}).get("count", 0),
            "openComplaints": open_complaints[pk],
            "openWorkOrders": open_work[pk],
            "visitorsToday": visitors_today[pk],
            "visitorsWaiting": visitors_waiting[pk],
            "openIncidents": incidents[pk],
            "guardsOnDuty": on_duty[pk],
            "staff": staff[pk],
            "serviceProviders": providers[pk],
            "bookingsWaiting": bookings[pk],
        }
        for pk in societies
    }


def financial(societies: dict) -> dict:
    nows = {pk: today(society) for pk, society in societies.items()}
    funds = defaultdict(list)
    for fund in Fund.objects.filter(society_id__in=societies, is_active=True).order_by("name"):
        funds[fund.society_id].append(fund)
    open_bills = Bill.objects.filter(
        society_id__in=societies, status__in=(Bill.Status.UNPAID, Bill.Status.PART_PAID)
    )
    late, this_month = Q(pk__in=[]), Q(pk__in=[])
    for pk, now in nows.items():
        late |= Q(society_id=pk, due_date__lt=now)
        this_month |= Q(society_id=pk, period=month_start(now))
    due = _by_society(open_bills, total=Sum(DUE))
    overdue = _by_society(open_bills.filter(late), total=Sum(DUE))
    billed = _by_society(
        Bill.objects.filter(this_month).exclude(status=Bill.Status.CANCELLED),
        billed=Sum(F("charges_total") + F("penalty_total") + F("adjustment_total")),
        collected=Sum("paid_total"),
    )
    held = _by_society(
        GatewayTransaction.objects.filter(society_id__in=societies), total=Sum("unapplied_amount")
    )
    waiting = _by_society(
        Expense.objects.filter(society_id__in=societies, status=Expense.Status.SUBMITTED),
        count=Count("pk"), total=Sum("amount"),
    )
    earliest = min((add_months(month_start(now), 1 - MONTHS) for now in nows.values()), default=None)
    flows = monthly_flow(list(societies), earliest) if societies else {}
    result = {}
    for pk, society in societies.items():
        now = nows[pk]
        first, current = add_months(month_start(now), 1 - MONTHS), month_start(now)
        flow = {month: values for month, values in flows.get(pk, {}).items() if month >= first}
        month = flow.get(current, {})
        bills = billed.get(pk, {})
        raised, received = bills.get("billed") or ZERO, bills.get("collected") or ZERO
        held_back = waiting.get(pk, {})
        result[pk] = {
            "currency": currency_of(society),
            "funds": [{"fundId": f.pk, "name": f.name, "balance": text(f.balance)} for f in funds[pk]],
            "totalBalance": text(sum((f.balance for f in funds[pk]), ZERO)),
            "months": [
                {
                    "month": f"{when:%Y-%m}",
                    "income": text(v["collections"] + v["otherIncome"] + v["refunds"]),
                    "expense": text(-v["expenses"]),
                }
                for when, v in sorted(flow.items())
            ],
            "thisMonth": {
                "collections": text(month.get("collections", ZERO) + month.get("refunds", ZERO)),
                "otherIncome": text(month.get("otherIncome")),
                "expenses": text(-month.get("expenses", ZERO)),
            },
            "collection": {
                "period": f"{current:%Y-%m}",
                "billed": text(raised),
                "collected": text(received),
                "percent": text(received * 100 / raised) if raised else None,
            },
            "outstandingDues": text(due.get(pk, {}).get("total")),
            "overdueDues": text(overdue.get(pk, {}).get("total")),
            "unappliedOnline": text(held.get(pk, {}).get("total")),
            "pendingApproval": {
                "count": held_back.get("count", 0), "amount": text(held_back.get("total")),
            },
        }
    return result


def currency_totals(money: dict) -> list:
    """Sums per currency. Different currencies are never added together."""
    totals: dict = {}
    for figures in money.values():
        row = totals.setdefault(
            figures["currency"],
            dict.fromkeys(("totalBalance", "outstandingDues", "overdueDues", "collections", "expenses"), ZERO),
        )
        for name in ("totalBalance", "outstandingDues", "overdueDues"):
            row[name] += Decimal(figures[name])
        for name in ("collections", "expenses"):
            row[name] += Decimal(figures["thisMonth"][name])
    return [
        {"currency": currency, **{name: text(value) for name, value in row.items()}}
        for currency, row in sorted(totals.items())
    ]


def statistics(societies: dict) -> dict:
    recent = _since(societies, RECENT_DAYS)
    flats = flat_counts(societies)
    complaints = _split(
        Complaint.objects.filter(society_id__in=societies), "status", Complaint.Status.values
    )
    work = _split(WorkOrder.objects.filter(society_id__in=societies), "status", WorkOrder.Status.values)
    visits = _split(Visit.objects.filter(recent), "status", Visit.Status.values)
    bookings = _split(AmenityBooking.objects.filter(recent), "status", AmenityBooking.Status.values)
    residents = _split(_current(societies), "relation", Occupancy.Relation.values)
    return {
        pk: {
            "flats": flats[pk],
            "residentsByRelation": residents[pk],
            "complaintsByStatus": complaints[pk],
            "workOrdersByStatus": work[pk],
            "recentDays": RECENT_DAYS,
            "visitorsByStatus": visits[pk],
            "bookingsByStatus": bookings[pk],
        }
        for pk in societies
    }
