import datetime as dt
from unittest import mock

from django.utils import timezone

from smly_apps.assets.models import AssetMaintenance
from smly_apps.assets.tasks import remind_due_maintenance
from smly_apps.complaints.tests.test_complaints import ComplaintTestCase
from smly_apps.notifications.models import Notification
from smly_apps.organizations.dates import today

BASE = "/api/v1/assets/"


class AssetTests(ComplaintTestCase):
    """`self.worker` is a signed-in member of staff."""

    def setUp(self):
        super().setUp()
        self.kind = self.ap(
            self.admin, "post", "categories/", {"society_id": self.green.pk, "name": "Lifts"}, 201
        )["categoryId"]
        self.asset = self.register()["assetId"]
        self.now = today(self.green)

    def ap(self, user, method, path="", body=None, expected=200):
        with self.captureOnCommitCallbacks(execute=True):
            return self.data(self.call(user, method, BASE + path, body), expected)

    def register(self, user=None, expected=201, **changes):
        body = {
            "society_id": self.green.pk, "category_id": self.kind, "name": "Lift A", "cost": "900000.00",
            **changes,
        }
        return self.ap(user or self.admin, "post", "", body, expected)

    def schedule(self, expected=201, user=None, due=0, **changes):
        body = {"title": "Service", "due_on": (self.now + dt.timedelta(days=due)).isoformat(), **changes}
        return self.ap(user or self.admin, "post", f"{self.asset}/maintenance/", body, expected)

    def done(self, row, user=None, expected=200, action="done", **body):
        path = f"{self.asset}/maintenance/{row['maintenanceId']}/{action}/"
        return self.ap(user or self.admin, "post", path, body, expected)

    def history(self, user=None) -> list:
        return self.ap(user or self.admin, "get", f"{self.asset}/maintenance-history/")["data"]

    def test_a_repeating_job_makes_one_next_entry(self):
        row = self.schedule(every_months=3)
        made = self.done(row, cost="1500.00", done_by="Otis")
        self.assertEqual((made["cost"], made["doneBy"]), ("1500.00", "Otis"))
        self.done(row, expected=409)
        self.assertEqual(len(self.history()), 2)
        following = self.history()[0]
        self.assertEqual((following["doneOn"], following["everyMonths"]), (None, 3))
        self.assertGreater(following["dueOn"], (self.now + dt.timedelta(days=80)).isoformat())
        self.assertEqual(self.done(following, action="cancel")["cancelledAt"] is None, False)
        # Cancelling one turn keeps the series; stopping it is asked for.
        after = self.history()[0]
        self.assertIsNone(after["doneOn"])
        self.done(after, action="cancel", stop_series=True)
        self.assertEqual(sum(1 for r in self.history() if not (r["doneOn"] or r["cancelledAt"])), 0)

    def test_staff_read_without_costs_and_mark_done(self):
        row = self.schedule()
        seen = self.ap(self.worker, "get", f"{self.asset}/")
        self.assertNotIn("cost", seen)
        self.assertNotIn("cost", self.history(self.worker)[0])
        self.register(self.worker, 403)
        self.schedule(403, self.worker)
        self.ap(self.worker, "patch", f"{self.asset}/", {"name": "x"}, 403)
        self.done(row, self.worker, 403, action="cancel")
        self.done(row, self.worker, 403, cost="10.00")
        made = self.done(row, self.worker)
        self.assertNotIn("cost", made)
        # Once done it leaves the staff list.
        self.assertEqual(self.history(self.worker), [])
        self.ap(self.admin, "delete", f"{self.asset}/")
        self.ap(self.worker, "get", f"{self.asset}/", expected=404)

    def test_who_is_refused(self):
        row = self.schedule()
        for user in (self.resident, self.watch):
            self.ap(user, "get", expected=403)
            self.done(row, user, 403)
        self.register(society_id=self.blue.pk, expected=404)
        self.register(category_id=999999, expected=404)
        self.schedule(expected=404, work_order_id=999999, title="Linked")
        self.done(row, expected=400, done_on="2099-01-01")
        self.ap(self.admin, "delete", f"{self.asset}/?confirm=true")
        self.schedule(409)

    def test_reminders_repeat_weekly(self):
        self.schedule()
        self.schedule(due=30, title="Ropes")
        self.assertEqual(remind_due_maintenance(), 1)
        self.assertEqual(remind_due_maintenance(), 0)
        self.assertEqual(
            list(Notification.objects.filter(event="asset_maintenance_due").values_list("user_id", flat=True)),
            [self.admin.pk],
        )
        AssetMaintenance.objects.update(reminded_at=timezone.now() - dt.timedelta(days=7))
        self.assertEqual(remind_due_maintenance(), 1)
        self.assertTrue(
            Notification.objects.filter(event="asset_maintenance_due", title__startswith="Overdue").exists()
        )

    def test_staff_dates_and_reopening(self):
        far = self.schedule(due=60, title="Far")
        self.done(far, self.worker, 409)
        row = self.schedule(every_months=1, due=-10)
        overdue = self.ap(self.worker, "get", "maintenance/overdue/")["data"]
        self.assertEqual([r["maintenanceId"] for r in overdue], [row["maintenanceId"]])
        self.assertNotIn("cost", overdue[0])
        self.done(row, self.worker, 400, done_on=(self.now - dt.timedelta(days=8)).isoformat())
        self.done(row, self.worker)
        self.assertTrue(Notification.objects.filter(event="asset_maintenance_done", user=self.admin).exists())
        self.done(row, self.worker, 403, action="reopen")
        self.assertIsNone(self.done(row, action="reopen")["doneOn"])
        open_jobs = [r for r in self.history() if not (r["doneOn"] or r["cancelledAt"])]
        self.assertEqual(len(open_jobs), 2)
        path = f"{self.asset}/maintenance/{row['maintenanceId']}/"
        moved = (self.now + dt.timedelta(days=3)).isoformat()
        self.assertEqual(self.ap(self.admin, "patch", path, {"due_on": moved})["dueOn"], moved)
        self.ap(self.admin, "patch", path, {"due_on": "0001-01-01"}, 400)

    def test_duplicates_dates_and_disposal(self):
        self.register(expected=409)
        self.register(serial_number="S1", name="Pump")
        self.register(serial_number="s1", name="Other", expected=409)
        self.register(name="Gate", bought_on="2099-01-01", expected=400)
        self.register(name="Gate", bought_on="2020-01-01", warranty_until="2019-01-01", expected=400)
        row = self.schedule()
        self.schedule(409)
        self.ap(self.admin, "delete", f"{self.asset}/", expected=409)
        self.ap(self.admin, "delete", f"{self.asset}/?confirm=true")
        self.done(row, expected=409)
        self.done(row, self.worker, 409)

    def test_a_reminder_that_cannot_be_stored_is_tried_again(self):
        self.schedule()
        with mock.patch("smly_apps.notifications.events.store", side_effect=RuntimeError):
            with self.assertLogs("smly_apps.assets.tasks", "ERROR"):
                self.assertEqual(remind_due_maintenance(), 0)
        self.assertIsNone(AssetMaintenance.objects.get().reminded_at)
        self.assertEqual(remind_due_maintenance(), 1)
