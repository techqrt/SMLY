"""The safeguards added after the M07 break tests."""
import datetime as dt

from smly_apps.maintenance.models import Bill
from smly_apps.maintenance.tests.test_maintenance import MaintenanceTestCase
from smly_apps.notifications.models import Notification
from smly_apps.residents.models import Occupancy, Resident
from smly_apps.testsupport.factories import make_user


class SafeguardTests(MaintenanceTestCase):
    def day(self, offset: int) -> str:
        return str(self.now + dt.timedelta(days=offset))

    def test_dates_stay_in_a_sensible_range(self):
        for due in ("1900-01-01", "9999-12-31"):
            self.bill(due_date=due, expected=400)
        self.bill(period="0001-01-01", expected=400)
        bill = self.bill()
        self.patch(f"bills/{bill['billId']}/", {"due_date": "9999-12-31"}, expected=400)
        self.pay(bill, "1.00", paid_on=self.day(-70), expected=400)
        self.pay(bill, "1.00", paid_on=self.day(-20))

    def test_a_one_off_bill_is_made_once(self):
        body = {"flat_id": self.flat.pk, "fund_id": self.fund.pk,
                "lines": [{"category_id": self.upkeep["categoryId"], "amount": "5.00"}]}
        self.post("bills/", body, expected=400)
        first = self.post("bills/", body, key="one")
        self.assertEqual(self.post("bills/", body, key="one", expected=200)["billId"], first["billId"])
        self.post("bills/", {**body, "notes": "other"}, key="one", expected=409)
        self.assertEqual(Bill.objects.count(), 1)

    def test_a_second_identical_payment_needs_confirm(self):
        bill = self.bill()
        self.pay(bill, "100.00", key="a")
        self.pay(bill, "100.00", key="b", expected=409)
        self.pay(bill, "100.00", key="b", confirm=True)

    def test_a_reversal_is_announced_and_its_key_is_spent(self):
        user = make_user("9400000009")
        resident = Resident.objects.create(society=self.green, user=user)
        Occupancy.objects.create(
            society=self.green, flat=self.flat, resident=resident, relation="owner", start_date=self.now,
        )
        bill = self.bill()
        payment = self.pay(bill, "100.00", key="a")
        with self.captureOnCommitCallbacks(execute=True):
            self.post(f"payments/{payment['paymentId']}/reverse/", {"reason": "Bounced"})
        self.assertTrue(Notification.objects.filter(user=user, event="payment_reversed").exists())
        self.pay(bill, "100.00", key="a", expected=409)

    def test_a_wrong_run_is_cancelled_at_once_and_stays_cancelled(self):
        plan = self.plan()
        self.generate()
        self.pay({"billId": Bill.objects.get(flat=self.flat).pk}, "10.00")
        body = {"plan_id": plan["planId"], "month": f"{self.month:%Y-%m}", "reason": "Wrong rate"}
        done = self.post("bills/cancel-month/", body, expected=200)
        self.assertEqual((done["cancelled"], done["keptWithPayments"]), (1, 1))
        self.assertEqual(self.generate(expected=200)["cancelledEarlier"], 1)
        self.assertEqual(self.generate(rebill_cancelled=True)["created"], 1)

    def test_look_alike_names_are_one_name(self):
        for name in ("Up\u200bkeep", "\uff35pkeep", " upkeep "):
            self.post("categories/", {"society_id": self.green.pk, "name": name}, expected=409)
        self.plan()
        for name in ("Mon\u200bthly", "\uff2donthly"):
            self.plan(name=name, expected=409)
