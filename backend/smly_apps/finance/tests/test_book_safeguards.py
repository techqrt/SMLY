import datetime as dt
import threading

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from smly.constants import Roles
from smly_apps.common.files import JPEG, PDF, safe_name
from smly_apps.finance.models import Expense, Fund, Income
from smly_apps.finance.tests import test_books
from smly_apps.testsupport.factories import access_token_for, make_member, make_society, make_user

FINANCE = test_books.FINANCE


class IncomeHistoryTests(test_books.BooksTestCase):
    def new_fund(self, name="Old"):
        return self.post("funds/", {"society_id": self.green.pk, "name": name, "fund_type": "other"})

    def test_a_correction_never_empties_the_past(self):
        fund, other = self.new_fund(), self.new_fund("Other")
        ago = str(self.now - dt.timedelta(days=10))
        row = self.income("100.00", fund_id=fund["fundId"], received_on=ago)
        self.approved("100.00", fund_id=fund["fundId"], expense_date=str(self.now - dt.timedelta(days=5)))
        self.income("100.00", key="i2", fund_id=fund["fundId"], reference="refill")
        url = f"income/{row['incomeId']}/"
        for change in ({"fund_id": other["fundId"]}, {"amount": "1.00"}, {"received_on": str(self.now)}):
            self.patch(url, change, expected=409)
        self.patch(url, {"amount": "150.00"})
        self.patch(url, {"received_on": str(self.now - dt.timedelta(days=8))})
        self.check_ledger()

    def test_dates_have_a_floor(self):
        fund = self.new_fund()
        self.income(fund_id=fund["fundId"], received_on="1999-12-31", expected=400)
        self.income(received_on=str(self.now - dt.timedelta(days=1)), expected=400)  # before the opening balance
        self.expense(expense_date="0001-01-01", expected=400)


class RepeatTests(test_books.BooksTestCase):
    def test_the_same_income_or_bill_needs_confirm(self):
        self.income(reference="CHQ 1")
        self.income(key="i2", reference="chq 1", confirm=False, expected=409)
        self.income(key="i3", reference="chq 2", confirm=False)
        self.expense(reference="INV-1")
        self.expense(reference="inv-1", confirm=False, expected=409)
        self.expense(reference="INV-1")  # confirmed

    def test_one_key_one_expense(self):
        first = self.expense(key="k", confirm=False)
        self.assertEqual(self.expense(key="k", confirm=False, expected=200)["expenseId"], first["expenseId"])
        self.expense("5.00", key="k", expected=409)
        self.expense(key="", expected=400)
        self.assertEqual(Expense.objects.count(), 1)


class LockedThingsTests(test_books.BooksTestCase):
    attach = test_books.AttachmentTests.attach

    def test_a_waiting_bill_stays_and_so_does_its_fund(self):
        row = self.expense("1.00", fund_id=self.reserve["fundId"])
        kept = self.attach(row)
        self.act(row, "submit")
        self.delete(f"expenses/{row['expenseId']}/attachments/{kept['fileId']}/", expected=409)
        self.attach(row)
        fund = self.post("funds/", {"society_id": self.green.pk, "name": "E", "fund_type": "other"})
        waiting = self.expense("1.00", fund_id=fund["fundId"], reference="w")
        self.act(waiting, "submit")
        refused = self.patch(f"funds/{fund['fundId']}/", {"is_active": False}, expected=409)
        self.assertIsNone(refused)
        self.act(waiting, "reject", {"reason": "x"})
        self.patch(f"funds/{fund['fundId']}/", {"is_active": False})
        self.act(waiting, "submit", expected=409)

    def test_category_names_are_cleaned(self):
        body = {"society_id": self.green.pk, "name": "Re\u200bpairs"}
        self.post("expense-categories/", body, expected=409)


class UploadNameTests(test_books.BooksTestCase):
    def test_the_ending_follows_the_content(self):
        self.assertEqual(safe_name("run.exe", PDF), "run.exe.pdf")
        self.assertEqual(safe_name("Photo.JPEG", JPEG), "Photo.JPEG")
        self.assertEqual(len(safe_name("a" * 150, PDF)), 150)
        self.assertEqual(safe_name("report.csv", "text/csv"), "report.csv")


class IncomeConcurrencyTests(TransactionTestCase):
    serialized_rollback = True

    def test_an_edit_that_waits_still_finds_the_income(self):
        society = make_society("RWP", "EDITRACE")
        rwp = make_user("9500000001")
        make_member(rwp, Roles.rwp_super_admin, organization=society.organization)
        token = access_token_for(rwp)

        def client():
            api = APIClient()
            api.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
            return api

        fund = client().post(f"{FINANCE}funds/", {
            "society_id": society.pk, "name": "M", "fund_type": "maintenance",
        }, format="json").json()["data"]
        row = client().post(f"{FINANCE}income/", {
            "fund_id": fund["fundId"], "amount": "100.00", "source": "Rent", "method": "cash",
        }, format="json", HTTP_IDEMPOTENCY_KEY="r").json()["data"]
        barrier, results = threading.Barrier(4), []

        def edit(amount):
            barrier.wait()
            try:
                url = f"{FINANCE}income/{row['incomeId']}/"
                results.append(client().patch(url, {"amount": amount}, format="json").status_code)
            finally:
                connection.close()

        threads = [threading.Thread(target=edit, args=(f"{number}.00",)) for number in (110, 120, 130, 140)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)
        self.assertEqual(results, [200] * 4)
        self.assertEqual(Fund.objects.get().balance, Income.objects.get().amount)
