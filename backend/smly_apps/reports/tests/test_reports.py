import csv
import datetime as dt
import io
from unittest import mock

from django.core.cache import cache
from openpyxl import load_workbook

from smly_apps.audit.models import AuditLog
from smly_apps.finance.models import Fund
from smly_apps.organizations.dates import today
from smly_apps.reports.catalog import REPORTS
from smly_apps.reports.tests.test_dashboards import SUPER, DashboardTestCase
from smly_apps.reports.throttles import ReportExportThrottle
from smly_apps.security.models import Gate, GuardShift
from smly_apps.staff.models import Staff
from smly_apps.visitors.models import Visit

BASE = "/api/v1/reports/"
HINDI = "कूरियर कुमार"


class ReportTestCase(DashboardTestCase):
    def setUp(self):
        super().setUp()
        cache.clear()
        unlimited = mock.patch.object(ReportExportThrottle, "rate", "1000/minute", create=True)
        unlimited.start()
        self.addCleanup(unlimited.stop)

    def report(self, name, user=None, expected=200, **query):
        return self.get(user or self.admin, self.url(f"{name}/", **query), expected)

    def url(self, path, **query) -> str:
        query = {"society_id": self.green.pk, **query}
        text = "&".join(f"{key}={value}" for key, value in query.items() if value is not None)
        return f"{BASE}{path}?{text}"

    def export(self, kind, report, user=None, expected=200, **query):
        response = self.call(user or self.admin, "get", self.url(f"export/{kind}/", report=report, **query))
        self.assertEqual(response.status_code, expected, response.content[:500])
        return response

    def csv_rows(self, report, **query) -> list:
        content = self.export("csv", report, **query).content.decode("utf-8-sig")
        return list(csv.reader(io.StringIO(content)))

    def summary(self, data) -> dict:
        return {row["key"]: row["value"] for row in data["summary"]}


class FigureTests(ReportTestCase):
    def test_money_reports_agree(self):
        self.bill(self.green, self.flat, self.fund, self.admin, paid="250.00")
        maintenance = self.report("maintenance")
        self.assertEqual(
            self.summary(maintenance),
            {"billed": "1000.00", "collected": "250.00", "outstanding": "750.00", "collectionPercent": "25.00"},
        )
        self.assertEqual((maintenance["data"][0]["flat"], maintenance["data"][0]["due"]), ("A 101", "750.00"))
        for group_by, label in (("month", f"{today(self.green):%Y-%m}"), ("year", f"{today(self.green):%Y}")):
            money = self.report("financial", group_by=group_by)
            self.assertEqual((money["data"][0]["period"], money["data"][0]["collections"]), (label, "250.00"))
        self.assertEqual(self.summary(money)["net"], "250.00")

    def test_every_report_opens_and_exports(self):
        self.bill(self.green, self.flat, self.fund, self.admin, paid="250.00")
        self.visit()
        for name in REPORTS:
            data = self.report(name)
            keys = [column["key"] for column in data["columns"]]
            for row in data["data"]:
                self.assertEqual(list(row), keys, name)
            for kind in ("csv", "excel", "pdf"):
                self.export(kind, name)
        self.assertEqual(AuditLog.objects.filter(action="report.exported").count(), len(REPORTS) * 3)

    def test_empty_period(self):
        data = self.report("visitors", from_date="2020-01-01", to_date="2020-01-31")
        self.assertEqual((data["data"], data["totalCount"], self.summary(data)["visits"]), ([], 0, 0))
        self.export("pdf", "visitors", from_date="2020-01-01", to_date="2020-01-31")

    def test_attendance_comes_from_check_ins(self):
        guard = Staff.objects.create(
            society=self.green, name="Raju", staff_type="security", joined_on=today(self.green)
        )
        gate = Gate.objects.create(society=self.green, name="Main")
        now = dt.datetime.now(dt.UTC)
        for hours, checked_in in ((30, now - dt.timedelta(hours=30)), (20, None)):
            GuardShift.objects.create(
                society=self.green, staff=guard, gate=gate, created_by=self.admin, checked_in_at=checked_in,
                starts_at=now - dt.timedelta(hours=hours), ends_at=now - dt.timedelta(hours=hours - 8),
            )
        data = self.report(
            "staff-attendance", from_date=today(self.green) - dt.timedelta(days=5), to_date=today(self.green)
        )
        self.assertEqual([row["attendance"] for row in data["data"]], ["present", "absent"])
        self.assertEqual(self.summary(data), {"shifts": 2, "present": 1, "absent": 1, "staffDays": 0})


class SafetyTests(ReportTestCase):
    def test_no_phone_numbers_or_emails(self):
        self.visit(phone="9123456789")
        for name in REPORTS:
            text = str(self.csv_rows(name))
            for private in ("9123456789", "9400000001", "9400000002", "9100000002"):
                self.assertNotIn(private, text, name)

    def test_typed_text_cannot_run_as_a_formula(self):
        for name in ("=HYPERLINK(1)", "+1", "-2+3", "@cmd", "  =1"):
            self.visit(name=name)
        written = [row[1] for row in self.csv_rows("visitors")[-5:]]
        self.assertEqual(written, ["'=HYPERLINK(1)", "'+1", "'-2+3", "'@cmd", "'=1"])
        sheet = load_workbook(io.BytesIO(self.export("excel", "visitors").content)).active
        self.assertFalse([c.value for row in sheet.iter_rows() for c in row if c.data_type == "f"])

    def test_hindi_reaches_every_format(self):
        self.visit(name=HINDI)
        self.assertIn(HINDI, str(self.csv_rows("visitors")))
        sheet = load_workbook(io.BytesIO(self.export("excel", "visitors").content)).active
        self.assertIn(HINDI, [c.value for row in sheet.iter_rows() for c in row])
        self.assertIn(b"NotoSansDevanagari", self.export("pdf", "visitors").content)
        bill = self.bill(self.green, self.flat, self.fund, self.admin)
        pdf = self.call(self.admin, "get", f"/api/v1/maintenance/bills/{bill['billId']}/receipt/")
        self.assertIn(b"NotoSansDevanagari", pdf.content)

    def test_export_matches_the_report(self):
        self.visit(name="One")
        self.visit(name="Two")
        shown = [row["name"] for row in self.report("visitors")["data"]]
        self.assertEqual([row[1] for row in self.csv_rows("visitors")[-2:]], shown)

    def test_dates_and_row_limit(self):
        self.report("visitors", from_date="2026-02-01", to_date="2026-01-01", expected=400)
        self.report("visitors", from_date="2025-01-01", to_date="2026-01-02", expected=400)
        self.report("visitors", from_date="2025-01-01", to_date="2025-12-31")
        self.report("visitors", from_date="2020-01-01", expected=400)
        self.export("csv", "visitors", from_date="2020-01-01", expected=400)
        self.visit()
        self.visit()
        with mock.patch("smly_apps.reports.views.reports.MAX_ROWS", 1):
            self.export("csv", "visitors", expected=400)
        self.assertEqual(Visit.objects.count(), 2)
        self.assertFalse(AuditLog.objects.filter(action="report.exported").exists())

    def test_who_is_refused(self):
        for user in (self.resident, self.watch, self.nobody):
            self.report("visitors", user=user, expected=403)
            self.export("csv", "visitors", user=user, expected=403)
        self.report("visitors", society_id=self.blue.pk, expected=404)
        self.export("csv", "visitors", society_id=self.blue.pk, expected=404)
        self.report("visitors", user=self.rwp, society_id=self.other.pk, expected=404)
        self.report("visitors", user=self.rwp)


class ConsolidatedTests(ReportTestCase):
    def test_rwp_sees_each_society_and_totals_per_currency(self):
        self.blue.settings = {"currency": "USD"}
        self.blue.save()
        Fund.objects.create(society=self.blue, name="Maintenance", fund_type="maintenance")
        self.bill(self.green, self.flat, self.fund, self.admin, paid="250.00")
        data = self.get(self.rwp, SUPER + "reports/")
        rows = {row["currency"]: row for row in data["data"]}
        self.assertEqual((rows["INR"]["collections"], rows["USD"]["collections"]), ("250.00", "0.00"))
        self.assertEqual(self.summary(data)["INR:Outstanding dues"], "750.00")
        self.export("pdf", "consolidated", user=self.rwp, society_id=None)
        self.export("csv", "consolidated", user=self.admin, society_id=None, expected=403)
        self.get(self.admin, SUPER + "reports/", 403)
        log = AuditLog.objects.get(action="report.exported")
        self.assertEqual((log.society_id, log.new_values["report"]), (None, "consolidated"))
