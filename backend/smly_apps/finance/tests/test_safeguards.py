"""The safeguards added after the M06 break tests."""
import datetime as dt

from django.utils import timezone

from smly_apps.finance.tests.test_finance import FINANCE, FinanceTestCase
from smly_apps.maintenance.models import Bill
from smly_apps.units.models import Building, Flat, Floor


class SafeguardTests(FinanceTestCase):
    def day(self, back: int) -> str:
        return (timezone.localdate() - dt.timedelta(days=back)).isoformat()

    def test_a_fund_with_unpaid_bills_stays(self):
        flat = self.make_flat()
        today = timezone.localdate()
        Bill.objects.create(
            society=self.green, number=1, flat=flat, fund_id=self.reserve["fundId"], period=today.replace(day=1),
            issue_date=today, due_date=today, charges_total=100,
        )
        url = f"{FINANCE}funds/{self.reserve['fundId']}/"
        self.data(self.call(self.admin, "patch", url, {"is_active": False}), 409)
        Bill.objects.update(status=Bill.Status.CANCELLED)
        self.data(self.call(self.admin, "patch", url, {"is_active": False}))

    def make_flat(self) -> Flat:
        tower = Building.objects.create(society=self.green, name="Tower")
        floor = Floor.objects.create(society=self.green, building=tower, number=1)
        return Flat.objects.create(society=self.green, building=tower, floor=floor, number="101")

    def test_money_cannot_leave_before_the_fund_had_it(self):
        self.transfer("100.00", key="early", transfer_date=self.day(1), expected=409)
        late = self.fund("Late")
        self.post(f"funds/{late['fundId']}/opening-balance/", {"amount": "100.00", "entry_date": self.day(10)})
        self.transfer("100.00", key="a", source=late, transfer_date=self.day(5))
        self.transfer("100.00", key="b", source=self.upkeep, target=late)
        # Money came back today, but the fund was empty five days ago.
        self.transfer("1.00", key="c", source=late, transfer_date=self.day(8), expected=409)
        self.transfer("100.00", key="d", source=late)

    def test_an_opening_balance_comes_first(self):
        path = f"funds/{self.reserve['fundId']}/opening-balance/"
        moved = self.transfer("10.00")
        self.post(path, {"amount": "5.00"}, expected=409)
        self.post(f"ledger/{moved['entries'][0]['entryId']}/reverse/", {"reason": "wrong"})
        self.post(path, {"amount": "5.00"})

    def test_look_alike_names_are_one_name(self):
        self.fund("Sinking Fund")
        for name in ("Sinking  Fund", "Sinking\u200b Fund", "Ｓinking Fund", " sinking fund "):
            self.fund(name, expected=409)
