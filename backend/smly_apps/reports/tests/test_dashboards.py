import uuid

from smly.constants import Roles
from smly_apps.complaints.tests.test_complaints import ComplaintTestCase
from smly_apps.finance.models import Fund
from smly_apps.maintenance.billing import month_start
from smly_apps.maintenance.tests.test_maintenance import make_flats
from smly_apps.organizations.dates import today
from smly_apps.testsupport.factories import make_member, make_user
from smly_apps.visitors.tests.test_visitors import VisitorTestCase, make_resident

MINE = "/api/v1/reports/dashboard/"
SUPER = "/api/v1/super-admin/"
SOCIETIES = "/api/v1/societies/"


class DashboardTestCase(VisitorTestCase):
    def setUp(self):
        super().setUp()
        self.fund = Fund.objects.create(society=self.green, name="Maintenance", fund_type="maintenance")

    def get(self, user, url, expected=200):
        return self.data(self.call(user, "get", url), expected)

    def send(self, url, body, user=None, **headers):
        return self.data(self.call(user or self.admin, "post", url, body, **headers), 201)

    def bill(self, society, flat, fund, admin, amount="1000.00", paid=None):
        base = "/api/v1/maintenance/"
        category = self.send(base + "categories/", {"society_id": society.pk, "name": "Upkeep"}, admin)
        bill = self.send(
            base + "bills/",
            {
                "flat_id": flat.pk, "fund_id": fund.pk,
                "lines": [{"category_id": category["categoryId"], "amount": amount}],
            },
            admin, HTTP_IDEMPOTENCY_KEY=uuid.uuid4().hex,
        )
        if paid:
            self.send(
                base + f"bills/{bill['billId']}/payments/", {"amount": paid, "method": "cash"}, admin,
                HTTP_IDEMPOTENCY_KEY=f"k{bill['billId']}",
            )
        return bill

    def mine(self, user) -> dict:
        return {row["societyId"]: row for row in self.get(user, MINE)["societies"]}


class SocietyDashboardTests(DashboardTestCase):
    def test_figures(self):
        self.bill(self.green, self.flat, self.fund, self.admin, paid="250.00")
        self.visit()
        data = self.get(self.admin, f"{SOCIETIES}{self.green.pk}/dashboard/")
        self.assertEqual(data["flats"], {"total": 2, "ownerOccupied": 1, "rented": 1, "vacant": 0})
        self.assertEqual((data["residents"], data["visitorsToday"], data["visitorsWaiting"]), (2, 1, 1))
        money = data["money"]
        self.assertEqual((money["totalBalance"], money["outstandingDues"]), ("250.00", "750.00"))
        self.assertEqual(
            money["collection"],
            {
                "period": f"{month_start(today(self.green)):%Y-%m}", "billed": "1000.00",
                "collected": "250.00", "percent": "25.00",
            },
        )
        # The same numbers as the finance dashboard.
        finance = self.get(self.admin, "/api/v1/finance/dashboard/")["societies"][0]
        for name in ("totalBalance", "outstandingDues", "overdueDues", "months", "thisMonth", "funds"):
            self.assertEqual(money[name], finance[name], name)

    def test_empty_period(self):
        money = self.get(self.admin, f"{SOCIETIES}{self.green.pk}/dashboard/")["money"]
        self.assertEqual((money["months"], money["collection"]["percent"]), ([], None))
        self.assertEqual(money["totalBalance"], "0.00")

    def test_statistics(self):
        self.visit()
        data = self.get(self.admin, f"{SOCIETIES}{self.green.pk}/statistics/")
        self.assertEqual(data["visitorsByStatus"]["pending"], 1)
        self.assertEqual(data["residentsByRelation"], {"owner": 1, "tenant": 1, "family": 0})
        self.assertEqual(data["complaintsByStatus"]["pending"], 0)

    def test_who_is_refused(self):
        for tail in ("dashboard/", "statistics/"):
            url = f"{SOCIETIES}{self.green.pk}/{tail}"
            for user in (self.resident, self.watch, self.nobody):
                self.get(user, url, 403)
            self.get(None, url, 401)
            self.get(self.rwp, url)
            self.get(self.admin, f"{SOCIETIES}{self.blue.pk}/{tail}", 404)
        self.get(self.rwp, f"{SOCIETIES}{self.other.pk}/dashboard/", 404)


class SuperAdminDashboardTests(DashboardTestCase):
    def test_totals_are_kept_per_currency(self):
        self.blue.settings = {"currency": "USD"}
        self.blue.save()
        self.bill(self.green, self.flat, self.fund, self.admin, paid="250.00")
        blue_fund = Fund.objects.create(society=self.blue, name="Maintenance", fund_type="maintenance")
        flat = make_flats(self.blue, ["1"])[0]
        make_resident(self.blue, flat, "9400000009")
        self.bill(self.blue, flat, blue_fund, self.rwp, amount="40.00")

        data = self.get(self.rwp, SUPER + "dashboard/")
        self.assertEqual(data["societies"], {"active": 2, "inactive": 0})
        self.assertEqual((data["totals"]["flats"]["total"], data["totals"]["residents"]), (3, 3))
        money = {row["currency"]: row for row in data["money"]}
        self.assertEqual((money["INR"]["outstandingDues"], money["USD"]["outstandingDues"]), ("750.00", "40.00"))

        financial = self.get(self.rwp, SUPER + "dashboard/financial-summary/")
        self.assertEqual(financial["totals"], data["money"])
        names = {row["societyId"] for row in financial["societies"]}
        self.assertEqual(names, {self.green.pk, self.blue.pk})
        operations = self.get(self.rwp, SUPER + "dashboard/operational-summary/")["societies"]
        self.assertEqual({row["societyId"] for row in operations}, names)
        one = self.get(self.rwp, f"{SUPER}societies/{self.blue.pk}/dashboard/")
        self.assertEqual(one["money"]["currency"], "USD")
        self.get(self.rwp, f"{SUPER}societies/{self.blue.pk}/financial-summary/")
        self.get(self.rwp, f"{SUPER}societies/{self.other.pk}/dashboard/", 404)

    def test_rwp_only(self):
        for url in (
            "dashboard/", "dashboard/financial-summary/", "dashboard/operational-summary/",
            f"societies/{self.green.pk}/dashboard/", f"societies/{self.green.pk}/financial-summary/",
        ):
            for user in (self.admin, self.resident, self.watch):
                self.get(user, SUPER + url, 403)


class MyDashboardTests(DashboardTestCase):
    def test_a_resident_sees_their_own_flat(self):
        self.bill(self.green, self.flat, self.fund, self.admin, paid="250.00")
        self.bill_for_second()
        self.visit()
        self.send(
            "/api/v1/community/announcements/",
            {"society_id": self.green.pk, "title": "Water cut", "body": "Tomorrow"},
        )
        row = self.mine(self.resident)[self.green.pk]
        self.assertNotIn("management", row)
        home = row["home"]
        self.assertEqual([flat["number"] for flat in home["flats"]], ["101"])
        self.assertEqual((home["dues"]["total"], home["dues"]["bills"]), ("750.00", 1))
        self.assertEqual([v["name"] for v in home["recentVisitors"]], ["Courier Kumar"])
        self.assertEqual([p["title"] for p in home["announcements"]], ["Water cut"])
        self.assertEqual(home["openComplaints"], {"count": 0, "latest": []})
        neighbour = self.mine(self.neighbour)[self.green.pk]["home"]
        self.assertEqual((neighbour["dues"]["total"], neighbour["recentVisitors"]), ("90.00", []))

    def bill_for_second(self):
        base = "/api/v1/maintenance/"
        category = self.send(base + "categories/", {"society_id": self.green.pk, "name": "Water"})
        self.send(
            base + "bills/",
            {
                "flat_id": self.second.pk, "fund_id": self.fund.pk,
                "lines": [{"category_id": category["categoryId"], "amount": "90.00"}],
            },
            HTTP_IDEMPOTENCY_KEY=uuid.uuid4().hex,
        )

    def test_each_role_gets_its_own_part(self):
        admin = self.mine(self.admin)[self.green.pk]
        self.assertEqual(set(admin), {"societyId", "name", "management"})
        guard = self.mine(self.watch)[self.green.pk]
        self.assertEqual(set(guard), {"societyId", "name", "gate"})
        self.assertEqual(set(self.mine(self.rwp)), {self.green.pk, self.blue.pk})
        self.get(self.nobody, MINE, 403)

    def test_a_role_does_not_carry_to_another_society(self):
        both = make_user("9700000001")
        make_member(both, Roles.society_admin, self.blue)
        make_member(both, Roles.guard, self.green)
        rows = self.mine(both)
        self.assertNotIn("management", rows[self.green.pk])
        self.assertIn("management", rows[self.blue.pk])
        self.assertNotIn("gate", rows[self.blue.pk])
        self.get(both, f"{SOCIETIES}{self.green.pk}/dashboard/", 404)


class AssignedWorkTests(ComplaintTestCase):
    def test_staff_see_their_open_work_and_residents_their_complaint(self):
        self.given()
        row = self.data(self.call(self.worker, "get", MINE))["societies"][0]
        self.assertEqual(set(row), {"societyId", "name", "work"})
        self.assertEqual(row["work"], {"openComplaints": 1, "openWorkOrders": 0})
        home = self.data(self.call(self.resident, "get", MINE))["societies"][0]["home"]
        self.assertEqual((home["openComplaints"]["count"], home["openComplaints"]["latest"][0]["title"]), (1, "Leak"))
