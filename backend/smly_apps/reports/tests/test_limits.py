import threading
from unittest import mock

from django.core.cache import cache

from smly_apps.organizations.dates import today
from smly_apps.reports import export
from smly_apps.reports.catalog import REPORTS, Period, consolidated_report
from smly_apps.reports.tests.test_dashboards import SUPER
from smly_apps.reports.tests.test_reports import BASE, ReportTestCase
from smly_apps.reports.throttles import ReportExportThrottle
from smly_apps.units.models import Building
from smly_apps.visitors.models import Visit


class PdfTextTests(ReportTestCase):
    def test_line_breaks_in_typed_text(self):
        self.visit()
        Visit.objects.update(purpose="a\n" * 99)
        self.export("pdf", "visitors")

    def test_every_column_of_every_report_fits_a_page(self):
        day = today(self.green)
        layouts = [build(Period(self.green, day, day)) for build in REPORTS.values()]
        layouts.append(consolidated_report({self.green.pk: self.green}, None, None))
        for report in layouts:
            for text in ("W" * 2000, "म\n" * 1000):
                row = [text] * len(report.columns)
                export.to_pdf(report, [report.title], [row])


class BoundsTests(ReportTestCase):
    def test_years_outside_the_range_are_refused(self):
        for query in ({"to_date": "9999-12-31"}, {"from_date": "0001-01-01", "to_date": "0001-12-31"}):
            self.report("visitors", expected=400, **query)
            self.export("csv", "visitors", expected=400, **query)
        self.get(self.rwp, f"{SUPER}reports/?to_date=9999-12-31", 400)

    def test_occupancy_by_building(self):
        other = Building.objects.create(society=self.green, name="Second")
        data = self.report("occupancy", building_id=other.pk)
        self.assertEqual((data["totalCount"], self.summary(data)["total"]), (0, 0))
        data = self.report("occupancy", building_id=self.flat.building_id)
        self.assertEqual(data["totalCount"], 2)
        self.report("occupancy", expected=404, building_id=999999)
        self.report("visitors", expected=400, building_id=self.flat.building_id)
        with mock.patch("smly_apps.reports.views.reports.MAX_ROWS", 1):
            self.assertIn(b"Choose one building", self.export("csv", "occupancy", expected=400).content)

    def test_occupancy_is_as_on_today(self):
        rows = self.csv_rows("occupancy", from_date="2020-01-01", to_date="2020-01-31")
        self.assertEqual(rows[2], [f"As on: {today(self.green)}"])
        self.assertRegex(rows[3][0], r"^Exported by .+ on \d{4}-\d{2}-\d{2} \d{2}:\d{2} \S+$")

    def test_export_limit_covers_all_formats(self):
        cache.clear()
        with mock.patch.object(ReportExportThrottle, "rate", "2/minute", create=True):
            self.export("csv", "visitors")
            self.export("pdf", "visitors")
            self.export("excel", "visitors", expected=429)
        self.report("visitors")


    def test_requests_sent_together_are_counted(self):
        cache.clear()
        allowed = []
        request = mock.Mock(user=mock.Mock(pk=1))

        def ask():
            allowed.append(ReportExportThrottle().allow_request(request, None))

        with mock.patch.object(ReportExportThrottle, "rate", "5/minute", create=True):
            threads = [threading.Thread(target=ask) for _ in range(40)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(allowed.count(True), 5)


class DeactivatedSocietyTests(ReportTestCase):
    def test_rwp_keeps_reading_it_and_totals_leave_it_out(self):
        self.green.is_active = False
        self.green.save(update_fields=["is_active"])
        numbers = self.get(self.rwp, f"{SUPER}dashboard/")["societies"]
        self.assertEqual(numbers["inactive"], 1)
        one = self.get(self.rwp, f"{SUPER}societies/{self.green.pk}/dashboard/")
        self.assertEqual((one["timezone"], one["date"]), ("Asia/Kolkata", str(today(self.green))))
        self.report("financial", user=self.rwp)
        self.export("csv", "financial", user=self.rwp)
        rows = self.get(self.rwp, f"{SUPER}reports/?limit=50")["data"]
        states = {row["society"]: row["state"] for row in rows}
        self.assertEqual(states[self.green.name], "inactive")
        summaries = self.get(self.rwp, f"{SUPER}dashboard/operational-summary/")["societies"]
        self.assertNotIn(self.green.pk, [row["societyId"] for row in summaries])
        self.report("financial", expected=403)
        self.get(self.admin, f"{BASE}dashboard/", 403)
