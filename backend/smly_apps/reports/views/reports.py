import datetime as dt

from django.db import transaction
from django.db.models import QuerySet
from django.http import Http404, HttpResponse
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from smly.constants import Roles
from smly_apps.audit.writer import record_audit
from smly_apps.common.names import known_as
from smly_apps.common.pagination import paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.maintenance.billing import month_start
from smly_apps.organizations.dates import today, zone_of
from smly_apps.organizations.models import Organization, Society
from smly_apps.organizations.settings_registry import currency_of
from smly_apps.reports.access import reportable
from smly_apps.reports.catalog import CONSOLIDATED, REPORTS, Period, Report, consolidated_report
from smly_apps.reports.dataclasses.request import ReportQuery
from smly_apps.reports.export import FORMATS, shown
from smly_apps.reports.serializers.request import check_period
from smly_apps.units.models import Building

MAX_ROWS = 10_000


def _value(value):
    return value if isinstance(value, int) else shown(value)


class ReportsView:
    data_get = "Data fetched successfully"

    def report_extract(self, name: str, params: ReportQuery, scope: TenantScope) -> Response:
        society, start, end, report = self._society_report(name, params, scope)
        return self._page(report, params, society=society, start=start, end=end)

    def consolidated_extract(self, params: ReportQuery, scope: TenantScope) -> Response:
        report = self._consolidated(params, scope)[1]
        return self._page(report, params, start=params.from_date, end=params.to_date)

    def export_extract(self, kind: str, params: ReportQuery, scope: TenantScope, user) -> HttpResponse:
        if params.report == CONSOLIDATED:
            if params.building_id:
                raise ValidationError({"building_id": "Only the occupancy report takes a building"})
            narrowed = scope.restrict_to_roles((Roles.rwp_super_admin,))
            if not narrowed.grants:
                raise PermissionDenied
            societies, report = self._consolidated(params, narrowed)
            society, start, end = None, params.from_date, params.to_date
            where = "All societies"
            organization = Organization.objects.filter(pk__in=narrowed.organization_ids).first()
        else:
            society, start, end, report = self._society_report(params.report, params, scope)
            where = f"{society.name} (amounts in {currency_of(society)})"
            if params.building_id:
                where += f", building {Building.objects.get(pk=params.building_id).name}"
            organization = society.organization

        count = report.rows.count() if isinstance(report.rows, QuerySet) else len(report.rows)
        if count > MAX_ROWS:
            # The occupancy report has no period to shorten.
            field, advice = (
                ("building_id", "Choose one building")
                if params.report == "occupancy"
                else ("from_date", "Choose a shorter period")
            )
            raise ValidationError({field: f"{count} rows is over the limit of {MAX_ROWS}. {advice}."})
        dates = f"{start or 'start of the month'} to {end or 'today'}"
        stated = f"As on: {report.as_on}" if report.as_on else f"Period: {dates}"
        rows = [report.row(found) for found in report.rows]
        write, suffix, content_type = FORMATS[kind]
        content = write(report, [report.title, where, stated, self._signature(user, society)], rows)
        with transaction.atomic():
            record_audit(
                "report.exported", society or organization, user, organization_id=organization.pk,
                society_id=society and society.pk,
                new_values={
                    "report": params.report, "format": kind, "rows": count,
                    "period": str(report.as_on or dates), "buildingId": params.building_id,
                },
            )
        response = HttpResponse(content, content_type=content_type)
        response["Content-Disposition"] = f'attachment; filename="{params.report}-report.{suffix}"'
        response["X-Content-Type-Options"] = "nosniff"
        response["Cache-Control"] = "private, no-store"
        return response

    @staticmethod
    def _signature(user, society) -> str:
        """So a file passed on still says where it came from."""
        if society:
            name, zone = known_as(society.pk, [user.pk])[user.pk][0], zone_of(society)
        else:
            name, zone = user.name, dt.UTC
        now = dt.datetime.now(zone)
        return f"Exported by {name or 'RWP'} on {now:%Y-%m-%d %H:%M} {now.tzname()}"

    @staticmethod
    def _society_report(name: str, params: ReportQuery, scope: TenantScope) -> tuple:
        if params.society_id not in reportable(scope):
            raise Http404
        society = Society.objects.select_related("organization").get(pk=params.society_id)
        end = params.to_date or today(society)
        start = params.from_date or month_start(end)
        check_period(start, end)
        if params.building_id and name != "occupancy":
            raise ValidationError({"building_id": "Only the occupancy report takes a building"})
        if params.building_id and not Building.objects.filter(pk=params.building_id, society=society).exists():
            raise Http404
        period = Period(society, start, end, params.building_id)
        return society, start, end, REPORTS[name](period, params.group_by)

    @staticmethod
    def _consolidated(params: ReportQuery, scope: TenantScope) -> tuple:
        societies = Society.objects.select_related("organization").in_bulk(reportable(scope))
        for society in societies.values():
            end = params.to_date or today(society)
            check_period(params.from_date or month_start(end), end)
        return societies, consolidated_report(societies, params.from_date, params.to_date)

    def _page(self, report: Report, params: ReportQuery, society=None, start=None, end=None) -> Response:
        found, meta = paginate(report.rows, params)
        start, end = (report.as_on, report.as_on) if report.as_on else (start, end)
        keys = [key for key, _, _ in report.columns]
        data = {
            "title": report.title,
            "fromDate": start and str(start),
            "toDate": end and str(end),
            "columns": [{"key": key, "heading": heading} for key, heading, _ in report.columns],
            "summary": [
                {"key": key, "label": label, "value": _value(value)} for key, label, value in report.summary
            ],
            "data": [dict(zip(keys, map(_value, report.row(item)), strict=True)) for item in found],
            **meta,
        }
        if society:
            data.update(societyId=society.pk, currency=currency_of(society))
        return success_response(self.data_get, data)
