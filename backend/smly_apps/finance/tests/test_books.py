import datetime as dt
import shutil
import tempfile
import threading
import uuid
from decimal import Decimal
from io import StringIO
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connection
from django.test import TransactionTestCase, override_settings
from rest_framework.test import APIClient

from smly.constants import Roles
from smly_apps.access.models import Permission, Role, RolePermission
from smly_apps.audit.models import AuditLog
from smly_apps.finance.models import Expense, ExpenseAttachment, Fund, LedgerEntry
from smly_apps.finance.tests.test_finance import FINANCE, FinanceTestCase
from smly_apps.maintenance.tests.test_maintenance import make_flats
from smly_apps.organizations.dates import today
from smly_apps.payments.tests.test_payments import make_resident
from smly_apps.residents.models import Occupancy
from smly_apps.testsupport.factories import access_token_for, make_member, make_society, make_user

PDF = b"%PDF-1.4 bill"


class BooksTestCase(FinanceTestCase):
    def setUp(self):
        super().setUp()
        self.now = today(self.green)
        self.repairs = self.post("expense-categories/", {"society_id": self.green.pk, "name": "Repairs"})
        self.flat = make_flats(self.green, ["101"])[0]
        self.resident = make_resident(self.green, self.flat, "9400000001")

    def patch(self, path, body, user=None, expected=200):
        return self.data(self.call(user or self.admin, "patch", FINANCE + path, body), expected)

    def delete(self, path, user=None, expected=200):
        return self.data(self.call(user or self.admin, "delete", FINANCE + path), expected)

    def income(self, amount="500.00", key="i1", expected=201, user=None, **changes):
        body = {
            "fund_id": self.upkeep["fundId"], "amount": amount, "source": "Hall rent",
            "received_from": "A. Person", "method": "cash", "confirm": True, **changes,
        }
        headers = {"HTTP_IDEMPOTENCY_KEY": key} if key else {}
        return self.data(self.call(user or self.admin, "post", f"{FINANCE}income/", body, **headers), expected)

    def expense(self, amount="200.00", expected=201, user=None, key=None, **changes):
        body = {
            "category_id": self.repairs["categoryId"], "fund_id": self.upkeep["fundId"], "amount": amount,
            "description": "Pipe repair", "vendor": "Plumber", "place": "Wing A", "confirm": True, **changes,
        }
        headers = {"HTTP_IDEMPOTENCY_KEY": uuid.uuid4().hex if key is None else key}
        return self.data(self.call(user or self.admin, "post", f"{FINANCE}expenses/", body, **headers), expected)

    def act(self, expense, action, body=None, user=None, expected=200):
        path = f"expenses/{expense['expenseId']}/{action}/"
        return self.post(path, body or {}, user=user, expected=expected)

    def approved(self, amount="200.00", **changes):
        row = self.expense(amount, **changes)
        self.act(row, "submit")
        return self.act(row, "approve")

    def money(self):
        return self.balance(self.upkeep)

    def check_ledger(self):
        call_command("check_fund_balances", stdout=StringIO())


class IncomeTests(BooksTestCase):
    def test_recorded_once(self):
        first = self.income()
        self.assertEqual((first["number"], first["amount"], self.money()), (1, "500.00", "1500.00"))
        self.assertEqual(self.income(expected=200)["incomeId"], first["incomeId"])
        self.income("600.00", expected=409)
        self.income(key="", expected=400)
        self.income(key="f", received_on=str(self.now + dt.timedelta(days=1)), expected=400)
        self.assertEqual(self.money(), "1500.00")

    def test_a_correction_keeps_history(self):
        row = self.income()
        url = f"income/{row['incomeId']}/"
        self.patch(url, {"source": "Hall booking"})
        self.assertEqual(LedgerEntry.objects.filter(entry_type="reversal").count(), 0)
        self.patch(url, {"amount": "700.00", "fund_id": self.reserve["fundId"]})
        self.assertEqual((self.money(), self.balance(self.reserve)), ("1000.00", "700.00"))
        self.post(f"{url}cancel/", {"reason": "Entered twice"}, expected=200)
        self.assertEqual(self.balance(self.reserve), "0.00")
        self.patch(url, {"amount": "1.00"}, expected=409)
        self.post(f"{url}cancel/", {"reason": "again"}, expected=409)
        self.check_ledger()

    def test_spent_money_cannot_be_taken_back(self):
        row = self.income()
        self.approved("1400.00")
        self.post(f"income/{row['incomeId']}/cancel/", {"reason": "x"}, expected=409)
        self.patch(f"income/{row['incomeId']}/", {"amount": "600.00"})
        self.assertEqual(self.money(), "200.00")
        self.check_ledger()

    def test_the_ledger_screen_cannot_reverse_it(self):
        self.income()
        entry = LedgerEntry.objects.get(entry_type="income")
        self.post(f"ledger/{entry.pk}/reverse/", {"reason": "x"}, expected=409)


    def test_a_correction_stays_in_its_month(self):
        earlier = self.now.replace(day=1) - dt.timedelta(days=1)
        fund = self.post("funds/", {"society_id": self.green.pk, "name": "Later", "fund_type": "other"})
        row = self.income(received_on=str(earlier), fund_id=fund["fundId"])
        self.patch(f"income/{row['incomeId']}/", {"amount": "700.00"})
        months = {m["month"]: m["otherIncome"] for m in self.get("cash-flow/")["societies"][0]["months"]}
        self.assertEqual(months[f"{earlier:%Y-%m}"], "700.00")
        self.assertEqual(months.get(f"{self.now:%Y-%m}", "0.00"), "0.00")


class ListTests(BooksTestCase):
    def test_sorting_holds_with_chosen_columns(self):
        for amount in ("20.00", "30.00", "10.00"):
            self.expense(amount)
        rows = self.get("expenses/?sort_by=amount&sort_order=desc&values=amount")["data"]
        self.assertEqual([r["amount"] for r in rows], ["30.00", "20.00", "10.00"])
        self.assertEqual(self.get("expenses/?search_key=plumb&filter_key=status&filter_value=draft")["totalCount"], 3)

    def test_changing_category_and_fund(self):
        row = self.expense()
        other = self.post("expense-categories/", {"society_id": self.green.pk, "name": "Lift"})
        url = f"expenses/{row['expenseId']}/"
        changed = self.patch(url, {"category_id": other["categoryId"], "fund_id": self.reserve["fundId"]})
        self.assertEqual((changed["categoryName"], changed["fundId"]), ("Lift", self.reserve["fundId"]))
        self.patch(url, {"status": "approved", "vendor": "x"}, expected=400)
        renamed = self.patch(f"expense-categories/{other['categoryId']}/", {"name": "Lifts"})
        self.assertEqual(renamed["name"], "Lifts")
        self.assertEqual(self.get("expense-categories/")["totalCount"], 2)
        self.income()
        self.assertEqual(self.get("income/?search_key=hall")["data"][0]["receivedFrom"], "A. Person")


class ApprovalTests(BooksTestCase):
    def test_money_leaves_only_at_approval(self):
        row = self.expense()
        self.assertEqual((row["status"], self.money()), ("draft", "1000.00"))
        self.act(row, "approve", expected=409)
        self.assertEqual(self.act(row, "submit")["status"], "submitted")
        self.patch(f"expenses/{row['expenseId']}/", {"amount": "1.00"}, expected=409)
        self.assertEqual(self.money(), "1000.00")
        done = self.act(row, "approve")
        self.assertEqual((done["status"], done["decidedBy"], self.money()), ("approved", "Green Admin", "800.00"))
        self.act(row, "approve", expected=409)
        self.assertEqual(self.money(), "800.00")
        actions = set(AuditLog.objects.values_list("action", flat=True))
        self.assertTrue({"expense_created", "expense_submitted", "expense_approved"} <= actions)

    def test_rejected_can_be_fixed_and_sent_again(self):
        row = self.expense()
        self.act(row, "submit")
        self.act(row, "reject", {"reason": ""}, expected=400)
        self.assertEqual(self.act(row, "reject", {"reason": "No bill"})["reason"], "No bill")
        self.patch(f"expenses/{row['expenseId']}/", {"amount": "150.00"})
        again = self.act(row, "submit")
        self.assertEqual((again["reason"], again["decidedBy"]), ("", None))
        self.act(row, "approve")
        self.assertEqual(self.money(), "850.00")

    def test_no_approval_without_money(self):
        row = self.expense("1000.01")
        self.act(row, "submit")
        self.act(row, "approve", expected=409)
        self.assertEqual(Expense.objects.get().status, "submitted")

    def test_cancel_gives_the_money_back(self):
        row = self.approved()
        url = f"expenses/{row['expenseId']}/"
        self.assertEqual(self.delete(url)["status"], "cancelled")
        self.assertEqual(self.money(), "1000.00")
        self.delete(url, expected=409)
        self.check_ledger()

    def test_recording_is_not_approving(self):
        role = Role.objects.create(
            code="clerk", name="Clerk", level=Role.Level.SOCIETY, organization=self.organization
        )
        for code in ("finance.view", "expense.create"):
            RolePermission.objects.create(role=role, permission=Permission.objects.get(code=code))
        clerk = make_user("9100000008")
        make_member(clerk, "clerk", self.green)
        row = self.expense(user=clerk)
        self.act(row, "submit", user=clerk)
        self.act(row, "approve", user=clerk, expected=403)
        self.act(row, "reject", {"reason": "x"}, clerk, 403)
        self.act(row, "approve")
        self.delete(f"expenses/{row['expenseId']}/", clerk, 404)
        self.assertEqual(self.money(), "800.00")

    def test_refused_values(self):
        self.expense(expense_date=str(self.now + dt.timedelta(days=1)), expected=400)
        self.expense(10, expected=400)
        self.delete(f"expense-categories/{self.repairs['categoryId']}/")
        self.expense(expected=409)
        self.post("expense-categories/", {"society_id": self.green.pk, "name": "REPAIRS"}, expected=409)

    def test_another_societys_things_are_not_there(self):
        row = self.approved()
        other = make_user("9100000009")
        make_member(other, Roles.society_admin, self.blue)
        for path in (f"expenses/{row['expenseId']}/", f"income/{self.income()['incomeId']}/"):
            self.get(path, other, 404)
        for action in ("submit", "approve"):
            self.act(row, action, user=other, expected=404)
        self.expense(user=other, expected=404)
        self.income(user=other, key="x", expected=404)
        self.assertEqual(self.get("expenses/", other)["totalCount"], 0)


class ResidentTests(BooksTestCase):
    def test_every_approved_expense_and_nothing_else(self):
        done = self.approved()
        draft = self.expense()
        self.income()
        rows = self.get("expenses/", self.resident)["data"]
        self.assertEqual([r["expenseId"] for r in rows], [done["expenseId"]])
        self.assertEqual(
            set(rows[0]),
            {"expenseId", "societyId", "number", "categoryName", "amount", "expenseDate", "vendor",
             "description", "place", "attachments"},
        )
        self.get(f"expenses/{draft['expenseId']}/", self.resident, 404)
        for path in ("income/", "cash-flow/", "balance-sheet/", "expense-categories/", "funds/", "ledger/"):
            self.get(path, self.resident, 403)
        self.expense(user=self.resident, expected=403)
        board = self.get("dashboard/", self.resident)["societies"][0]
        self.assertEqual(board["totalBalance"], "1300.00")
        self.assertEqual(board["months"][-1]["expense"], "200.00")
        self.assertNotIn("outstandingDues", board)
        self.assertNotIn("A. Person", str(board))

    def test_ends_with_the_flat(self):
        self.approved()
        Occupancy.objects.update(end_date=self.now)
        self.get("expenses/", self.resident, 403)
        self.get("dashboard/", self.resident, 403)
        for user in (self.guard, self.owner, self.nobody):
            self.get("expenses/", user, 403)


class ReportTests(BooksTestCase):
    def test_figures_follow_the_ledger(self):
        self.income()
        row = self.approved()
        self.approved("100.00")
        self.delete(f"expenses/{row['expenseId']}/")
        self.transfer("50.00")
        waiting = self.expense("30.00")
        self.act(waiting, "submit")
        month = self.get("cash-flow/")["societies"][0]["months"][-1]
        self.assertEqual(
            (month["opening"], month["otherIncome"], month["expenses"], month["net"]),
            ("1000.00", "500.00", "-100.00", "1400.00"),
        )
        sheet = self.get("balance-sheet/")["societies"][0]
        self.assertEqual((sheet["totalFunds"], sheet["netPosition"]), ("1400.00", "1400.00"))
        before = self.get(f"balance-sheet/?as_of={self.now - dt.timedelta(days=1)}")["societies"][0]
        self.assertEqual(before["totalFunds"], "0.00")
        board = self.get("dashboard/")["societies"][0]
        self.assertEqual(board["pendingApproval"], {"count": 1, "amount": "30.00"})
        self.assertEqual(board["thisMonth"]["expenses"], "100.00")
        self.get(f"dashboard/?society_id={self.blue.pk}", expected=404)
        self.assertEqual(len(self.get("dashboard/", self.rwp)["societies"]), 2)


class AttachmentTests(BooksTestCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        override = override_settings(PRIVATE_MEDIA_ROOT=folder)
        override.enable()
        self.addCleanup(override.disable)

    def attach(self, expense, content=PDF, name="bill.pdf", user=None, expected=201):
        client = APIClient()
        client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token_for(user or self.admin)}")
        url = f"{FINANCE}expenses/{expense['expenseId']}/attachments/"
        response = client.post(url, {"file": SimpleUploadedFile(name, content)}, format="multipart")
        return self.data(response, expected)

    def link(self, expense, file, user=None, expected=200):
        return self.get(f"expenses/{expense['expenseId']}/attachments/{file['fileId']}/", user, expected)

    def test_content_decides_and_size_is_limited(self):
        row = self.expense()
        self.attach(row, b"<script>", "x.pdf", expected=400)
        self.attach(row, PDF + b"0" * (5 * 1024 * 1024), expected=400)
        kept = self.attach(row, b"\x89PNG\r\n\x1a\nxx", "../../evil.exe")
        self.assertEqual((kept["contentType"], kept["name"]), ("image/png", "evil.exe.png"))
        stored = ExpenseAttachment.objects.get().file.name
        self.assertRegex(stored, rf"^expenses/{self.green.pk}/[0-9a-f]{{32}}\.png$")
        for _ in range(4):
            self.attach(row)
        self.attach(row, expected=409)

    def test_signed_link_and_access(self):
        row = self.expense()
        file = self.attach(row)
        self.link(row, file, self.resident, 404)
        self.act(row, "submit")
        self.act(row, "approve")
        url = self.link(row, file, self.resident)["url"]
        response = APIClient().get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), PDF)
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertIn("attachment", response["Content-Disposition"])
        self.assertEqual(APIClient().get(url[:-2] + "x/").status_code, 400)
        with mock.patch("time.time", return_value=dt.datetime.now().timestamp() + 301):
            self.assertEqual(APIClient().get(url).status_code, 400)
        Occupancy.objects.update(end_date=self.now)
        self.assertEqual(APIClient().get(url).status_code, 404)

    def test_locked_once_approved(self):
        row = self.expense()
        file = self.attach(row)
        path = f"expenses/{row['expenseId']}/attachments/{file['fileId']}/"
        second = self.attach(row)
        with self.captureOnCommitCallbacks(execute=True):
            self.delete(f"expenses/{row['expenseId']}/attachments/{second['fileId']}/")
        self.act(row, "submit")
        self.act(row, "approve")
        self.attach(row, expected=409)
        self.delete(path, expected=409)
        self.attach(row, user=self.resident, expected=403)
        other = make_user("9100000009")
        make_member(other, Roles.society_admin, self.blue)
        self.link(row, file, other, 404)


class ApprovalConcurrencyTests(TransactionTestCase):
    serialized_rollback = True

    def test_two_approvals_cannot_overspend(self):
        society = make_society("RWP", "BOOKRACE")
        rwp = make_user("9500000001")
        make_member(rwp, Roles.rwp_super_admin, organization=society.organization)
        token = access_token_for(rwp)

        def send(path, body, **headers):
            client = APIClient()
            client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
            return client.post(FINANCE + path, body, format="json", **headers)

        fund = send("funds/", {
            "society_id": society.pk, "name": "M", "fund_type": "maintenance", "opening_balance": "100.00",
        }).json()["data"]
        category = send("expense-categories/", {"society_id": society.pk, "name": "C"}).json()["data"]
        ids = []
        for number in range(2):
            row = send("expenses/", {
                "category_id": category["categoryId"], "fund_id": fund["fundId"], "amount": "80.00",
                "description": "x", "reference": str(number),
            }, HTTP_IDEMPOTENCY_KEY=str(number)).json()["data"]
            send(f"expenses/{row['expenseId']}/submit/", {})
            ids.append(row["expenseId"])
        results, barrier = [], threading.Barrier(2)

        def approve(pk):
            barrier.wait()
            try:
                results.append(send(f"expenses/{pk}/approve/", {}).status_code)
            finally:
                connection.close()

        threads = [threading.Thread(target=approve, args=(pk,)) for pk in ids]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(results), [200, 409])
        self.assertEqual(Fund.objects.get().balance, Decimal("20.00"))
