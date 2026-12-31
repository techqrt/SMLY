from django.db.models import Q
from django.http import Http404
from rest_framework.response import Response

from smly.constants import Roles
from smly_apps.access.permission_registry import Perm
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.community.access import addressed_posts
from smly_apps.community.models import Post
from smly_apps.complaints.access import assigned_to
from smly_apps.complaints.models import Complaint
from smly_apps.complaints.views.complaints import OPEN as OPEN_COMPLAINTS
from smly_apps.maintenance.access import resident_bills
from smly_apps.maintenance.models import Bill
from smly_apps.organizations.dates import today, zone_of
from smly_apps.organizations.models import Society
from smly_apps.reports.access import reportable
from smly_apps.reports.figures import (
    CLOSED_WORK,
    ZERO,
    currency_totals,
    financial,
    operational,
    statistics,
    text,
)
from smly_apps.residents.access import current_occupancies
from smly_apps.security.models import Incident
from smly_apps.system.views.backup import backup_health
from smly_apps.visitors.access import resident_visits, viewer_occupancies
from smly_apps.visitors.expiry import waiting as waiting_visits
from smly_apps.visitors.models import Visit
from smly_apps.work_orders.models import WorkOrder

RECENT = 5


def _societies(ids) -> dict:
    return Society.objects.select_related("organization").in_bulk(ids)


def _named(societies: dict, figures: dict) -> list:
    """Each row says whose day it was counted on: societies can be in different timezones."""
    return [
        {
            "societyId": pk, "name": societies[pk].name, "timezone": zone_of(societies[pk]).key,
            "date": str(today(societies[pk])), **figures[pk],
        }
        for pk in sorted(societies)
    ]


def _active(societies: dict) -> dict:
    return {pk: society for pk, society in societies.items() if society.is_active}


def _one(scope: TenantScope, society_id: int) -> dict:
    if society_id not in reportable(scope):
        raise Http404
    return _societies([society_id])


class DashboardView:
    data_get = "Data fetched successfully"

    def _ok(self, data: dict) -> Response:
        return success_response(self.data_get, data)

    # One society, for its admin or RWP.

    def society_extract(self, scope: TenantScope, society_id: int) -> Response:
        societies = _one(scope, society_id)
        return self._ok(_named(societies, self._management(societies))[0])

    def society_financial_extract(self, scope: TenantScope, society_id: int) -> Response:
        societies = _one(scope, society_id)
        return self._ok(_named(societies, financial(societies))[0])

    def society_statistics_extract(self, scope: TenantScope, society_id: int) -> Response:
        societies = _one(scope, society_id)
        return self._ok(_named(societies, statistics(societies))[0])

    # All societies, for RWP.

    def organization_extract(self, scope: TenantScope) -> Response:
        every = _societies(reportable(scope))
        societies = _active(every)
        operations, money = operational(societies), financial(societies)
        totals: dict = {}
        for figures in operations.values():
            for name, value in figures.items():
                if name != "flats":
                    totals[name] = totals.get(name, 0) + value
            for name, value in figures["flats"].items():
                totals.setdefault("flats", {})[name] = totals.get("flats", {}).get(name, 0) + value
        return self._ok(
            {
                "societies": {"active": len(societies), "inactive": len(every) - len(societies)},
                "totals": totals,
                "money": currency_totals(money),
                "backup": backup_health(),
            }
        )

    def organization_financial_extract(self, scope: TenantScope) -> Response:
        societies = _societies(scope.society_ids)
        money = financial(societies)
        return self._ok({"totals": currency_totals(money), "societies": _named(societies, money)})

    def organization_operational_extract(self, scope: TenantScope) -> Response:
        societies = _societies(scope.society_ids)
        return self._ok({"societies": _named(societies, operational(societies))})

    # Whoever is signed in.

    def mine_extract(self, scope: TenantScope, user) -> Response:
        """Per society, one part for each hat the caller wears there."""
        societies = _societies(scope.society_ids)
        managing = scope.restrict_to_permissions((Perm.report_view,)).society_ids
        guarding = scope.restrict_to_roles((Roles.guard,)).society_ids
        management = self._management({pk: societies[pk] for pk in societies if pk in managing})
        result = []
        for pk in sorted(societies):
            data = {"societyId": pk, "name": societies[pk].name}
            if pk in management:
                data["management"] = management[pk]
            if current_occupancies(user, [pk]).exists():
                data["home"] = self._home(scope.restrict_to_society(pk), user, societies[pk])
            if pk in guarding:
                data["gate"] = {
                    "visitorsWaiting": Visit.objects.filter(waiting_visits(), society_id=pk).count(),
                    "openIncidents": Incident.objects.filter(
                        society_id=pk, status=Incident.Status.OPEN
                    ).count(),
                }
            work = self._work(scope.restrict_to_society(pk), user)
            if work:
                data["work"] = work
            result.append(data)
        return self._ok({"societies": result})

    @staticmethod
    def _management(societies: dict) -> dict:
        operations, money = operational(societies), financial(societies)
        return {pk: {**operations[pk], "money": money[pk]} for pk in societies}

    @staticmethod
    def _work(scope: TenantScope, user) -> dict | None:
        mine = assigned_to(scope, user)
        complaints = Complaint.objects.filter(mine, status__in=OPEN_COMPLAINTS).count()
        orders = WorkOrder.objects.filter(mine).exclude(status__in=CLOSED_WORK).count()
        if not complaints and not orders:
            return None
        return {"openComplaints": complaints, "openWorkOrders": orders}

    def _home(self, scope: TenantScope, user, society: Society) -> dict:
        flats = [
            {"flatId": row.flat_id, "number": row.flat.number, "relation": row.relation}
            for row in current_occupancies(user, [society.pk]).select_related("flat").order_by("flat_id")
        ]
        viewers = viewer_occupancies(user, [society.pk])
        own = resident_visits(viewers)
        due = ZERO
        bills = list(
            resident_bills(scope, user)
            .filter(status__in=(Bill.Status.UNPAID, Bill.Status.PART_PAID))
            .order_by("due_date", "pk")
        )
        for bill in bills:
            due += bill.charges_total + bill.penalty_total + bill.adjustment_total - bill.paid_total
        visits = Visit.objects.filter(own).select_related("flat").order_by("-created_at", "-pk")[:RECENT]
        complaints = Complaint.objects.filter(own, status__in=OPEN_COMPLAINTS).order_by("-created_at", "-pk")
        posts = (
            addressed_posts(scope, user, Post.Kind.ANNOUNCEMENT)
            .filter(Q(removed_at__isnull=True))
            .filter(Q(shows_until__isnull=True) | Q(shows_until__gte=today(society)))
            .order_by("-pinned", "-created_at", "-pk")[:RECENT]
        )
        return {
            "flats": flats,
            "dues": {
                "total": text(due),
                "bills": len(bills),
                "nextDueDate": str(bills[0].due_date) if bills else None,
            },
            "recentVisitors": [
                {
                    "visitId": v.pk, "flat": v.flat.number, "name": v.name, "status": v.status,
                    "createdAt": v.created_at.isoformat(),
                }
                for v in visits
            ],
            "openComplaints": {
                "count": complaints.count(),
                "latest": [
                    {"complaintId": c.pk, "title": c.title, "status": c.status} for c in complaints[:RECENT]
                ],
            },
            "announcements": [{"postId": p.pk, "title": p.title, "pinned": p.pinned} for p in posts],
        }
