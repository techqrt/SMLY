from unittest.mock import AsyncMock, patch

from datetime import timedelta

from django.utils import timezone

from smly.constants import Roles
from smly_apps.access.models import RolePermission
from smly_apps.accounts.models import User
from smly_apps.complaints.models import ComplaintEvent
from smly_apps.complaints.tests.test_complaints import ComplaintTestCase
from smly_apps.finance.models import Expense
from smly_apps.notifications.models import Notification
from smly_apps.testsupport.factories import access_token_for, make_member, make_user
from smly_apps.testsupport.push import MemoryPushSender
from smly_apps.visitors.tests.test_visitors import client_for
from smly_apps.work_orders.tasks import remind_work

BASE = "/api/v1/work-orders/"
FINANCE = "/api/v1/finance/"


class WorkTestCase(ComplaintTestCase):
    def wo(self, user, method, path="", body=None, expected=200):
        with self.captureOnCommitCallbacks(execute=True):
            return self.data(self.call(user, method, BASE + path, body), expected)

    def order(self, budget="5000.00", expected=201, user=None, **changes):
        body = {
            "society_id": self.green.pk, "title": "Paint", "description": "Paint the gate",
            "budget": budget, **changes,
        }
        return self.wo(user or self.admin, "post", "", body, expected)

    def step(self, pk, action, user=None, body=None, expected=200):
        return self.wo(user or self.admin, "post", f"{pk}/{action}/", body or {}, expected)

    def limit(self, value):
        url = f"/api/v1/societies/{self.green.pk}/settings/"
        return self.data(self.call(self.admin, "patch", url, {"work_approval_limit": value}))

    def mine(self) -> int:
        self.limit("10000.00")
        pk = self.order()["workOrderId"]
        self.step(pk, "assign", body={"staff_id": self.staff_id})
        return pk


class ApprovalTests(WorkTestCase):
    def test_no_limit_means_every_order_is_approved_first(self):
        row = self.order("1.00")
        self.assertEqual(row["status"], "pending_approval")
        pk = row["workOrderId"]
        self.step(pk, "assign", body={"staff_id": self.staff_id}, expected=409)
        self.step(pk, "start", expected=409)
        for user in (self.worker, self.resident, self.watch):
            self.step(pk, "approve", user, expected=403)
        self.assertEqual(self.step(pk, "approve")["status"], "approved")
        self.step(pk, "approve", expected=409)

    def test_the_limit_and_raising_a_budget(self):
        self.limit("10000.00")
        self.assertEqual(self.order("10000.00")["status"], "approved")
        over = self.order("10000.01")
        self.assertEqual(over["status"], "pending_approval")
        pk = self.order()["workOrderId"]
        self.assertEqual(self.wo(self.admin, "patch", f"{pk}/", {"budget": "9000.00"})["status"], "approved")
        held = self.wo(self.admin, "patch", f"{pk}/", {"budget": "20000.00"})
        self.assertEqual(held["status"], "pending_approval")
        # Bringing it back down releases it without asking.
        self.assertEqual(self.wo(self.admin, "patch", f"{pk}/", {"budget": "9000.00"})["status"], "approved")
        self.wo(self.admin, "patch", f"{pk}/", {"budget": "20000.00"})
        self.step(pk, "reject", body={}, expected=400)
        # Only the increase is refused.
        row = self.step(pk, "reject", body={"note": "Too high"})
        self.assertEqual((row["status"], row["budget"], row["approvedBudget"]), ("approved", "9000.00", "9000.00"))
        # An order never let through is rejected as a whole.
        pk = over["workOrderId"]
        self.assertEqual(self.step(pk, "reject", body={"note": "Too high"})["status"], "rejected")
        again = self.wo(self.admin, "patch", f"{pk}/", {"description": "Gate only"})
        self.assertEqual(again["status"], "pending_approval")
        self.step(pk, "reject", body={"note": "Still too high"})
        self.wo(self.admin, "patch", f"{pk}/", {"budget": "15000.00"})
        row = self.step(pk, "approve")
        self.assertEqual((row["status"], row["approvedBudget"]), ("approved", "15000.00"))

    def test_raising_during_work_stops_it_then_resumes(self):
        pk = self.mine()
        self.step(pk, "start", self.worker)
        self.wo(self.admin, "patch", f"{pk}/", {"budget": "50000.00"})
        self.step(pk, "complete", self.worker, expected=409)
        self.assertEqual(self.step(pk, "approve")["status"], "in_progress")

    def test_the_limit_setting_is_checked(self):
        url = f"/api/v1/societies/{self.green.pk}/settings/"
        self.data(self.call(self.admin, "patch", url, {"work_approval_limit": "-1"}), 400)
        self.limit("100")
        self.assertIsNone(self.limit(None)["work_approval_limit"])


class WorkTests(WorkTestCase):
    def test_review_closes_the_order_and_queues_the_complaint(self):
        self.limit("10000.00")
        complaint = self.raise_one()["complaintId"]
        self.device(self.admin, "phone-a")
        self.device(self.worker, "phone-w")
        pk = self.order(complaint_id=complaint)["workOrderId"]
        self.step(pk, "assign", body={"staff_id": self.staff_id})
        self.assertEqual(MemoryPushSender.sent[-1]["token"], "phone-w")
        self.assertEqual(self.wo(self.worker, "get", "my-assignments/")["totalCount"], 1)
        seen = self.wo(self.worker, "get", f"{pk}/")
        self.assertEqual({"budget", "spent", "approvedBy"} & set(seen), set())
        self.step(pk, "start", self.worker)
        self.assertEqual(self.step(pk, "complete", self.worker)["status"], "in_review")
        self.assertEqual(self.cp(self.admin, "get", f"{complaint}/")["status"], "in_review")
        self.step(pk, "confirm", self.worker, expected=403)
        self.step(pk, "send-back", body={"note": "Second coat"})
        self.step(pk, "complete", self.worker)
        self.assertEqual(self.step(pk, "confirm")["status"], "completed")
        self.wo(self.admin, "delete", f"{pk}/", expected=409)
        notes = [e["note"] for e in self.wo(self.worker, "get", f"{pk}/history/?limit=50")["data"]]
        self.assertIn("Second coat", notes)
        # A finished complaint takes no new work.
        self.cp(self.admin, "post", f"{complaint}/confirm/", {})
        self.order(expected=409, complaint_id=complaint)

    def test_changes_reach_the_admins_socket_only(self):
        with patch("smly_apps.notifications.events.get_channel_layer") as layer:
            layer.return_value.group_send = send = AsyncMock()
            self.order()
        self.assertEqual({call.args[0] for call in send.call_args_list}, {f"society.{self.green.pk}.complaints"})
        self.assertEqual(send.call_args_list[0].args[1]["event"], "work_order_created")

    def test_an_admin_records_the_work(self):
        self.limit("10000.00")
        pk = self.order()["workOrderId"]
        self.step(pk, "start")
        self.assertEqual(self.step(pk, "complete")["status"], "completed")

    def test_expenses_are_drafts_and_count_when_approved(self):
        fund = {"society_id": self.green.pk, "name": "General", "fund_type": "maintenance"}
        fund_id = self.data(self.call(self.admin, "post", FINANCE + "funds/", fund), 201)["fundId"]
        category = {"society_id": self.green.pk, "name": "Repairs"}
        category_id = self.data(
            self.call(self.admin, "post", FINANCE + "expense-categories/", category), 201
        )["categoryId"]
        body = {"category_id": category_id, "fund_id": fund_id, "amount": "700.00", "description": "Paint"}
        held = self.order()["workOrderId"]
        self.wo(self.admin, "post", f"{held}/expenses/", body, 409)
        self.step(held, "approve")
        made = self.wo(self.admin, "post", f"{held}/expenses/", body, 201)
        self.assertEqual(made["status"], "draft")
        self.assertEqual(self.wo(self.admin, "get", f"{held}/")["spent"], "0.00")
        url = f"{FINANCE}expenses/{made['expenseId']}/"
        self.data(self.call(self.admin, "post", url + "submit/", {}))
        opening = {"amount": "1000.00"}
        self.call(self.admin, "post", f"{FINANCE}funds/{fund_id}/opening-balance/", opening)
        self.data(self.call(self.admin, "post", url + "approve/", {}))
        self.assertEqual(Expense.objects.get(pk=made["expenseId"]).status, "approved")
        self.assertEqual(self.wo(self.admin, "get", f"{held}/")["spent"], "700.00")
        self.assertEqual(self.wo(self.admin, "get", f"{held}/expenses/")["totalCount"], 1)
        self.wo(self.worker, "get", f"{held}/expenses/", expected=403)
        RolePermission.objects.filter(role__code=Roles.society_admin, permission__code="expense.create").delete()
        self.wo(self.admin, "post", f"{held}/expenses/", body, 403)

    def test_leaving_returns_the_work(self):
        pk = self.mine()
        self.data(self.call(self.admin, "delete", f"/api/v1/users/staff/{self.staff_id}/"))
        row = self.wo(self.admin, "get", f"{pk}/")
        self.assertEqual((row["status"], row["assignedStaffId"]), ("approved", None))

    def test_a_removed_provider_loses_the_work_and_the_access(self):
        self.limit("10000.00")
        provider = self.data(self.call(self.admin, "post", "/api/v1/service-providers/", {
            "society_id": self.green.pk, "business_name": "Raju Works", "contact_person": "Raju",
            "phone": "9700000001",
        }), 201)["providerId"]
        raju = User.objects.get(phone__endswith="9700000001")
        pk = self.order()["workOrderId"]
        self.step(pk, "assign", body={"provider_id": provider})
        self.assertEqual(self.wo(raju, "get", "my-assignments/")["totalCount"], 1)
        self.step(pk, "start", raju)
        self.data(self.call(self.admin, "delete", f"/api/v1/service-providers/{provider}/"))
        self.wo(raju, "get", f"{pk}/", expected=403)
        self.step(pk, "complete", raju, expected=403)
        row = self.wo(self.admin, "get", f"{pk}/")
        self.assertEqual((row["status"], row["assignedProviderId"]), ("approved", None))

    def test_work_released_while_held_is_not_in_progress(self):
        pk = self.mine()
        self.step(pk, "start", self.worker)
        self.wo(self.admin, "patch", f"{pk}/", {"budget": "50000.00"})
        self.data(self.call(self.admin, "delete", f"/api/v1/users/staff/{self.staff_id}/"))
        self.assertEqual(self.step(pk, "approve")["status"], "approved")

    def test_who_and_where(self):
        self.limit("10000.00")
        pk = self.order()["workOrderId"]
        for user in (self.resident, self.watch, self.worker):
            self.order(expected=403, user=user)
            self.wo(user, "get", expected=403)
            self.wo(user, "get", f"{pk}/", expected=404)
            self.wo(user, "get", f"{pk}/history/", expected=404)
            self.step(pk, "start", user, expected=404)
        other = make_user("9100000009")
        make_member(other, Roles.society_admin, self.blue)
        self.assertEqual(self.wo(other, "get")["totalCount"], 0)
        self.wo(other, "get", f"{pk}/", expected=404)
        self.step(pk, "approve", other, expected=404)
        self.step(pk, "assign", other, {"staff_id": self.staff_id}, 404)
        self.order(user=other, expected=404)
        self.step(pk, "assign", body={"provider_id": 999999}, expected=404)
        self.step(pk, "assign", body={}, expected=400)


class BreakTestFixes(WorkTestCase):
    def setUp(self):
        super().setUp()
        self.limit("1000.00")
        self.fund = self.money("funds/", {"name": "Main", "fund_type": "maintenance", "opening_balance": "100000.00"})["fundId"]
        self.head = self.money("expense-categories/", {"name": "Repairs"})["categoryId"]

    def money(self, path, body, expected=201):
        if path in ("funds/", "expense-categories/"):
            body = {"society_id": self.green.pk, **body}
        return self.data(self.call(self.admin, "post", FINANCE + path, body), expected)

    def spend(self, pk, amount, expected=201, **more):
        body = {"category_id": self.head, "fund_id": self.fund, "amount": amount, "description": "Parts", **more}
        return self.wo(self.admin, "post", f"{pk}/expenses/", body, expected)

    def started(self, budget="500.00", **changes):
        pk = self.order(budget, **changes)["workOrderId"]
        self.step(pk, "assign", body={"staff_id": self.staff_id})
        self.step(pk, "start", self.worker)
        return pk

    def test_a_split_job_needs_approval(self):
        complaint = self.raise_one()["complaintId"]
        self.assertEqual(self.order("900.00", complaint_id=complaint)["status"], "approved")
        second = self.order("900.00", complaint_id=complaint)
        self.assertEqual(second["status"], "pending_approval")

    def test_the_complaint_waits_for_every_order(self):
        complaint = self.raise_one()["complaintId"]
        first = self.started("100.00", complaint_id=complaint)
        second = self.order("100.00", complaint_id=complaint)["workOrderId"]
        self.step(first, "complete", self.worker)
        self.assertEqual(self.cp(self.admin, "get", f"{complaint}/")["status"], "pending")
        self.wo(self.admin, "delete", f"{second}/")
        self.assertEqual(self.cp(self.admin, "get", f"{complaint}/")["status"], "in_review")

    def test_a_closed_complaint_is_told_on_the_order(self):
        complaint = self.raise_one()["complaintId"]
        pk = self.order("100.00", complaint_id=complaint)["workOrderId"]
        self.cp(self.resident, "delete", f"{complaint}/")
        actions = [e["action"] for e in self.wo(self.admin, "get", f"{pk}/history/")["data"]]
        self.assertIn("complaint_closed", actions)

    def test_cancelling_started_work(self):
        pk = self.started()
        self.wo(self.admin, "delete", f"{pk}/", expected=400)
        self.wo(self.admin, "delete", f"{pk}/?reason=Vendor+changed")
        self.spend(pk, "100.00")
        self.assertIn("Vendor changed", [e["note"] for e in self.wo(self.admin, "get", f"{pk}/history/")["data"]])
        unstarted = self.order("100.00")["workOrderId"]
        self.wo(self.admin, "delete", f"{unstarted}/")
        self.spend(unstarted, "10.00", 409)

    def test_spending_past_the_budget(self):
        pk = self.started()
        first = self.spend(pk, "400.00")["expenseId"]
        self.spend(pk, "200.00", 409)
        self.data(self.call(self.admin, "patch", f"{FINANCE}expenses/{first}/", {"amount": "900.00"}))
        self.money(f"expenses/{first}/submit/", {}, 200)
        self.money(f"expenses/{first}/approve/", {}, 409)
        self.wo(self.admin, "patch", f"{pk}/", {"budget": "1000.00"})
        self.money(f"expenses/{first}/approve/", {}, 200)
        self.step(pk, "complete", self.worker)
        self.spend(pk, "500.00", 409)
        self.spend(pk, "500.00", confirm=True)
        self.assertEqual(self.wo(self.admin, "get", f"{pk}/")["approvedBudget"], "1400.00")

    def test_a_retry_makes_one(self):
        client = client_for(access_token_for(self.admin))
        body = {"society_id": self.green.pk, "title": "A", "description": "B", "budget": "10.00"}
        first = self.data(client.post(BASE, body, format="json", HTTP_IDEMPOTENCY_KEY="w1"), 201)
        again = self.data(client.post(BASE, body, format="json", HTTP_IDEMPOTENCY_KEY="w1"), 200)
        self.assertEqual(first["workOrderId"], again["workOrderId"])
        url = f"{BASE}{first['workOrderId']}/expenses/"
        cost = {"category_id": self.head, "fund_id": self.fund, "amount": "5.00", "description": "Parts"}
        one = self.data(client.post(url, cost, format="json", HTTP_IDEMPOTENCY_KEY="e1"), 201)
        two = self.data(client.post(url, cost, format="json", HTTP_IDEMPOTENCY_KEY="e1"), 200)
        self.assertEqual(one["expenseId"], two["expenseId"])
        self.data(client.post(url, {**cost, "amount": "6.00"}, format="json", HTTP_IDEMPOTENCY_KEY="e1"), 409)

    def test_the_worker_hears_of_changes(self):
        pk = self.started()
        self.wo(self.admin, "patch", f"{pk}/", {"description": "Both gates"})
        self.wo(self.admin, "patch", f"{pk}/", {"budget": "5000.00"})
        self.step(pk, "reject", body={"note": "No"})
        told = set(Notification.objects.filter(user=self.worker).values_list("event", flat=True))
        wanted = {"work_order_changed", "work_order_on_hold", "work_order_increase_rejected"}
        self.assertLessEqual(wanted, told)

    def test_overdue_work_and_waiting_reviews_are_chased(self):
        late = self.started(due_date="2020-01-01")
        self.order("10.00", due_date="2099-01-01")
        found = self.wo(self.admin, "get", "?filter_key=overdue&filter_value=true")["data"]
        self.assertEqual([(r["workOrderId"], r["overdue"]) for r in found], [(late, True)])
        self.assertEqual(self.wo(self.admin, "get", "?filter_key=overdue&filter_value=false")["totalCount"], 1)
        complaint = self.raise_one()["complaintId"]
        self.cp(self.admin, "post", f"{complaint}/assign/", {"staff_id": self.staff_id})
        self.do(complaint, "start", self.worker)
        self.do(complaint, "complete", self.worker)
        remind_work()
        self.assertFalse(Notification.objects.filter(event="complaint_review_due").exists())
        ComplaintEvent.objects.filter(action="in_review").update(created_at=timezone.now() - timedelta(days=2))
        remind_work()
        remind_work()
        for event in ("complaint_review_due", "work_order_overdue"):
            self.assertEqual(Notification.objects.filter(event=event, user=self.admin).count(), 1)
