import shutil
import tempfile
import threading
from zoneinfo import ZoneInfo

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection, transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from smly.constants import Roles
from smly_apps.access.models import Permission, Role, RolePermission
from smly_apps.accounts.models import User
from smly_apps.finance.models import Expense, ExpenseAttachment
from smly_apps.maintenance.tests.test_maintenance import make_flats
from smly_apps.residents.models import Occupancy
from smly_apps.residents.occupancy import end
from smly_apps.service_providers.models import ServiceBooking, ServiceProvider
from smly_apps.service_providers.release import cancel_unanswered
from smly_apps.service_providers.tests.test_providers import BASE, ProviderTestCase
from smly_apps.testsupport.factories import (
    access_token_for,
    make_member,
    make_society,
    make_user,
)
from smly_apps.testsupport.push import MemoryPushSender
from smly_apps.visitors.tests.test_visitors import PNG, client_for, make_resident

FINANCE = "/api/v1/finance/"
PDF_BYTES = b"%PDF-1.4 invoice"


class BookingTestCase(ProviderTestCase):
    def setUp(self):
        super().setUp()
        self.provider_id = self.provider()["providerId"]
        self.category_id = self.category()["categoryId"]
        self.service_id = self.service(self.provider_id, self.category_id)["serviceId"]
        self.worker = self.account()

    def act(self, user, method, path, body=None, expected=200):
        with self.captureOnCommitCallbacks(execute=True):
            return self.sp(user, method, path, body, expected)

    def book(self, expected=201, user=None, **changes):
        body = {"service_id": self.service_id, "flat_id": self.flat.pk, **changes}
        return self.act(user or self.resident, "post", "bookings/", body, expected)

    def step(self, booking_id, action, user=None, body=None, expected=200):
        return self.act(user or self.worker, "post", f"bookings/{booking_id}/{action}/", body or {}, expected)

    def done(self) -> int:
        pk = self.book()["bookingId"]
        self.step(pk, "accept")
        self.step(pk, "complete", body={"final_amount": "300.00"})
        return pk


class BookingTests(BookingTestCase):
    def test_from_request_to_payment(self):
        self.device(self.worker, "phone-w")
        self.device(self.resident, "phone-r")
        row = self.book(notes="Kitchen tap")
        pk = row["bookingId"]
        self.assertEqual((row["status"], row["quotedPrice"]), ("requested", "250.00"))
        self.assertNotIn("bookedBy", row)
        self.assertEqual(MemoryPushSender.sent[-1]["token"], "phone-w")
        seen = self.sp(self.worker, "get", f"bookings/{pk}/")
        self.assertEqual((seen["flatNumber"], bool(seen["bookedByPhone"])), ("101", True))
        self.step(pk, "complete", expected=409)
        self.assertEqual(self.step(pk, "accept", body={"quoted_price": "280.00"})["quotedPrice"], "280.00")
        self.assertEqual(MemoryPushSender.sent[-1]["token"], "phone-r")
        self.step(pk, "accept", expected=409)
        payment = {"amount": "300.00", "method": "cash"}
        self.step(pk, "record-payment", self.resident, payment, 409)
        self.step(pk, "complete", body={"final_amount": "300.00"})
        self.step(pk, "cancel", self.resident, expected=409)
        paid = self.step(pk, "record-payment", self.resident, payment)
        self.assertEqual((paid["paidAmount"], paid["paidMethod"]), ("300.00", "cash"))
        self.step(pk, "record-payment", self.resident, payment, 409)

    def test_who_may_do_what(self):
        pk = self.book()["bookingId"]
        # Only the provider answers.
        for user in (self.resident, self.admin, self.watch):
            self.step(pk, "accept", user, expected=403)
        other = self.provider(phone="9700000002")["providerId"]
        stranger = Occupancy.objects.get(flat=self.second).resident.user
        self.assertTrue(other)
        self.sp(stranger, "get", f"bookings/{pk}/", expected=404)
        self.step(pk, "cancel", stranger, expected=404)
        self.step(pk, "cancel", self.admin, expected=404)
        self.book(404, self.neighbour)
        self.book(404, self.watch)
        self.book(404, self.admin)
        self.assertEqual(self.sp(self.watch, "get", "bookings/")["totalCount"], 0)
        self.assertEqual(self.sp(self.admin, "get", "bookings/")["totalCount"], 1)
        self.assertEqual(self.sp(self.worker, "get", "my-assignments/")["totalCount"], 1)
        self.assertEqual(self.sp(self.admin, "get", f"{self.provider_id}/assignments/")["totalCount"], 1)
        self.sp(self.resident, "get", f"{self.provider_id}/assignments/", expected=403)
        self.sp(self.resident, "get", "my-assignments/", expected=403)

    def test_the_societys_own_booking(self):
        row = self.book(user=self.admin, flat_id=None)
        self.assertIsNone(row["flatId"])
        self.assertEqual(self.sp(self.resident, "get", "bookings/")["totalCount"], 0)
        self.assertEqual(self.step(row["bookingId"], "cancel", self.admin)["status"], "cancelled")

    def test_a_provider_can_back_out_and_times_must_be_ahead(self):
        self.book(400, preferred_at=(timezone.now() - timezone.timedelta(hours=1)).isoformat())
        pk = self.book()["bookingId"]
        self.step(pk, "accept")
        row = self.step(pk, "decline", body={"reason": "Unwell"})
        self.assertEqual((row["status"], row["declineReason"]), ("declined", "Unwell"))

    def test_withdrawn_services_are_not_booked(self):
        self.sp(self.admin, "delete", f"services/{self.service_id}/")
        self.book(409)

    def test_another_society(self):
        pk = self.book()["bookingId"]
        other = make_user("9100000009")
        make_member(other, Roles.society_admin, self.blue)
        self.sp(other, "get", f"bookings/{pk}/", expected=404)
        self.assertEqual(self.sp(other, "get", "bookings/")["totalCount"], 0)
        self.book(404, other, flat_id=None)
        self.sp(other, "get", f"{self.provider_id}/assignments/", expected=404)

    def test_leaving_the_flat_ends_access(self):
        pk = self.book()["bookingId"]
        Occupancy.objects.filter(flat=self.flat).update(end_date=timezone.now().date())
        self.step(pk, "cancel", self.resident, expected=404)


class ReviewTests(BookingTestCase):
    def test_once_after_completion_then_hidden(self):
        pk = self.book()["bookingId"]
        good = {"rating": 4, "comment": "Neat work"}
        self.step(pk, "review", self.resident, good, 409)
        self.step(pk, "accept")
        self.step(pk, "complete")
        self.step(pk, "review", self.worker, good, 404)
        self.step(pk, "review", self.resident, {"rating": 6}, 400)
        review = self.step(pk, "review", self.resident, good, 201)["reviewId"]
        self.step(pk, "review", self.resident, good, 409)
        row = self.sp(self.neighbour, "get", f"{self.provider_id}/reviews/")["data"][0]
        self.assertEqual(set(row), {"reviewId", "rating", "comment", "createdAt"})
        found = self.sp(self.resident, "get", f"{self.provider_id}/")
        self.assertEqual((found["averageRating"], found["reviewCount"]), ("4.0", 1))
        self.sp(self.resident, "post", f"reviews/{review}/hide/", {"reason": "Rude"}, 403)
        self.sp(self.admin, "post", f"reviews/{review}/hide/", {"reason": "Rude"})
        self.assertEqual(self.count(self.resident, f"{self.provider_id}/reviews/"), 0)
        self.assertEqual(self.count(self.admin, f"{self.provider_id}/reviews/"), 1)
        row = self.sp(self.resident, "get")["data"][0]
        self.assertEqual((row["averageRating"], row["reviewCount"]), (None, 0))


class InvoiceTestCase(BookingTestCase):
    def setUp(self):
        super().setUp()
        fund = {"society_id": self.green.pk, "name": "General", "fund_type": "maintenance"}
        self.fund_id = self.data(self.call(self.admin, "post", FINANCE + "funds/", fund), 201)["fundId"]
        category = {"society_id": self.green.pk, "name": "Repairs"}
        self.expense_category = self.data(
            self.call(self.admin, "post", FINANCE + "expense-categories/", category), 201
        )["categoryId"]

    def invoice(self, expected=201, user=None, **changes):
        body = {
            "provider_id": self.provider_id, "number": "RW-1", "amount": "1200.00",
            "description": "Pump repair", **changes,
        }
        return self.sp(user or self.admin, "post", "invoices/", body, expected)

    def upload(self, invoice_id, content=PDF_BYTES, expected=201):
        response = client_for(access_token_for(self.admin)).post(
            f"{BASE}invoices/{invoice_id}/upload-file/", {"file": SimpleUploadedFile("i.pdf", content)},
            format="multipart",
        )
        return self.data(response, expected)

    def expense(self, invoice_id, expected=201, user=None, **changes):
        body = {"category_id": self.expense_category, "fund_id": self.fund_id, **changes}
        return self.sp(user or self.admin, "post", f"invoices/{invoice_id}/create-expense/", body, expected)


class InvoiceTests(InvoiceTestCase):
    def test_an_invoice_becomes_one_draft_expense(self):
        pk = self.invoice()["invoiceId"]
        self.invoice(409)
        self.upload(pk, b"nope", 400)
        self.upload(pk)
        link = self.sp(self.admin, "get", f"invoices/{pk}/file/")["url"]
        self.assertEqual(b"".join(APIClient().get(link).streaming_content), PDF_BYTES)
        row = self.expense(pk)
        self.assertEqual((row["status"], row["expenseStatus"]), ("expensed", "draft"))
        made = Expense.objects.get(pk=row["expenseId"])
        self.assertEqual((str(made.amount), made.vendor, made.reference), ("1200.00", "Raju Works", "RW-1"))
        self.assertIsNone(made.ledger_entry_id)
        self.assertEqual(ExpenseAttachment.objects.get(expense=made).file.read(), PDF_BYTES)
        self.expense(pk, 409)
        self.sp(self.admin, "post", f"invoices/{pk}/cancel/", {}, 409)
        self.data(self.call(self.admin, "delete", f"{FINANCE}expenses/{made.pk}/"))
        self.assertNotEqual(self.expense(pk)["expenseId"], made.pk)

    def test_who_and_where(self):
        for user in (self.resident, self.watch, self.worker):
            self.invoice(403, user)
            self.sp(user, "get", "invoices/", expected=403)
        pk = self.invoice()["invoiceId"]
        other = make_user("9100000009")
        make_member(other, Roles.society_admin, self.blue)
        self.sp(other, "get", f"invoices/{pk}/", expected=404)
        self.expense(pk, 404, other)
        RolePermission.objects.filter(role__code=Roles.society_admin, permission__code="expense.create").delete()
        self.expense(pk, 403)
        RolePermission.objects.create(
            role=Role.objects.get(code=Roles.society_admin),
            permission=Permission.objects.get(code="expense.create"),
        )
        self.invoice(404, other)
        self.expense(pk, 404, fund_id=999999)
        self.invoice(404, number="RW-2", booking_id=999999)

    def test_cancelled_invoice_frees_its_number(self):
        pk = self.invoice()["invoiceId"]
        self.sp(self.admin, "post", f"invoices/{pk}/cancel/", {})
        self.expense(pk, 409)
        self.invoice()


class BreakTestFixes(InvoiceTestCase):
    """The gaps found by the M12 break tests."""

    def keyed(self, key, expected=201, **changes):
        body = {"service_id": self.service_id, "flat_id": self.flat.pk, **changes}
        response = client_for(access_token_for(self.resident)).post(
            f"{BASE}bookings/", body, format="json", HTTP_IDEMPOTENCY_KEY=key
        )
        return self.data(response, expected)

    def age(self, booking_id, days):
        then = timezone.now() - timezone.timedelta(days=days)
        ServiceBooking.objects.filter(pk=booking_id).update(created_at=then)

    def test_the_bookers_name_is_the_one_the_society_typed(self):
        Occupancy.objects.filter(flat=self.flat).update(entered_name="Typed Here")
        User.objects.filter(pk=self.resident.pk).update(name="Typed Elsewhere")
        pk = self.book()["bookingId"]
        for user in (self.worker, self.admin):
            self.assertEqual(self.sp(user, "get", f"bookings/{pk}/")["bookedBy"], "Typed Here")

    def test_preferred_times(self):
        ahead = timezone.localtime(timezone.now(), ZoneInfo("Asia/Kolkata")) + timezone.timedelta(hours=2)
        row = self.book(preferred_at=ahead.strftime("%Y-%m-%dT%H:%M:00"))
        stored = ServiceBooking.objects.get(pk=row["bookingId"]).preferred_at
        self.assertEqual(stored, ahead.replace(second=0, microsecond=0))
        past = (ahead - timezone.timedelta(hours=4)).strftime("%Y-%m-%dT%H:%M:00")
        self.book(400, preferred_at=past)
        self.book(400, preferred_at="9999-01-01T10:00:00Z")

    def test_moving_out_cancels_open_bookings(self):
        pk = self.book()["bookingId"]
        self.step(pk, "accept")
        occupancy = Occupancy.objects.get(flat=self.flat, resident__user=self.resident)
        with transaction.atomic():
            end(occupancy, timezone.now().date(), self.admin)
        row = self.sp(self.worker, "get", f"bookings/{pk}/")
        self.assertEqual(row["status"], "cancelled")
        self.assertNotIn("bookedByPhone", row)

    def test_deactivating_a_provider_cancels_open_bookings(self):
        pk = self.book()["bookingId"]
        self.sp(self.admin, "delete", f"{self.provider_id}/")
        row = self.sp(self.resident, "get", f"bookings/{pk}/")
        self.assertEqual((row["status"], row["declineReason"]), ("cancelled", "The provider is no longer listed"))

    def test_unanswered_requests_lapse(self):
        old, fresh = self.book()["bookingId"], self.book()["bookingId"]
        self.age(old, 8)
        self.step(old, "accept", expected=409)
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(cancel_unanswered(), 1)
        self.assertEqual(ServiceBooking.objects.get(pk=old).status, "cancelled")
        self.assertEqual(ServiceBooking.objects.get(pk=fresh).status, "requested")

    def test_a_retry_books_once(self):
        first = self.keyed("k1")["bookingId"]
        self.assertEqual(self.keyed("k1", 200)["bookingId"], first)
        self.keyed("k1", 409, notes="Something else")
        self.assertEqual(ServiceBooking.objects.count(), 1)

    def test_payments_can_be_corrected(self):
        pk = self.done()
        wrong = {"amount": "1.00", "method": "cash"}
        before = (timezone.now() - timezone.timedelta(days=400)).date().isoformat()
        self.step(pk, "record-payment", self.resident, {**wrong, "paid_on": before}, 400)
        self.step(pk, "record-payment", self.resident, wrong)
        right = {"amount": "300.00", "method": "cash"}
        self.step(pk, "record-payment", self.resident, right, 409)
        row = self.step(pk, "record-payment", self.resident, {**right, "confirm": True})
        self.assertEqual(row["paidAmount"], "300.00")

    def test_nobody_rates_their_own_work(self):
        pk = self.done()
        ServiceBooking.objects.filter(pk=pk).update(booked_by=self.worker, flat=None)
        ServiceProvider.objects.filter(pk=self.provider_id).update(user=self.admin)
        ServiceBooking.objects.filter(pk=pk).update(booked_by=self.admin)
        self.step(pk, "review", self.admin, {"rating": 5}, 409)

    def test_a_repeated_business_name_needs_confirm(self):
        body = {"society_id": self.green.pk, "business_name": "  raju   WORKS ", "contact_person": "R",
                "phone": "9700000005"}
        self.sp(self.admin, "post", "", body, 409)
        self.sp(self.admin, "post", "", {**body, "confirm": True}, 201)

    def test_invoice_numbers_are_compared_loosely(self):
        self.invoice(number="INV 9")
        for number in ("INV9", "inv-9", "INV 9\u200b"):
            self.invoice(409, number=number)
        self.invoice(number="INV/19")

    def test_the_expense_keeps_the_invoice_amount(self):
        pk = self.invoice()["invoiceId"]
        expense = self.expense(pk)["expenseId"]
        url = f"{FINANCE}expenses/{expense}/"
        self.data(self.call(self.admin, "patch", url, {"amount": "5000.00"}), 409)
        self.data(self.call(self.admin, "delete", url))
        self.assertEqual(self.sp(self.admin, "get", f"invoices/{pk}/")["status"], "open")

    def test_what_an_invoice_may_be_for(self):
        self.invoice(409, booking_id=self.book()["bookingId"])
        dropped = self.book(user=self.admin, flat_id=None)["bookingId"]
        self.step(dropped, "cancel", self.admin)
        self.invoice(409, booking_id=dropped)
        self.invoice(booking_id=self.book(user=self.admin, flat_id=None)["bookingId"])

    def test_hiding_needs_a_reason_and_can_be_undone(self):
        pk = self.done()
        review = self.step(pk, "review", self.resident, {"rating": 1}, 201)["reviewId"]
        self.sp(self.admin, "post", f"reviews/{review}/hide/", {}, 400)
        self.sp(self.admin, "post", f"reviews/{review}/hide/", {"reason": "Abuse"})
        self.assertEqual(self.sp(self.resident, "get", f"{self.provider_id}/")["hiddenReviewCount"], 1)
        self.sp(self.resident, "post", f"reviews/{review}/unhide/", {}, 403)
        self.sp(self.admin, "post", f"reviews/{review}/unhide/", {})
        self.assertEqual(self.sp(self.resident, "get", f"{self.provider_id}/")["reviewCount"], 1)


class RaceTests(TransactionTestCase):
    serialized_rollback = True

    def test_accept_and_cancel_at_once_give_one(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        society = make_society("RWP", "BOOK")
        flat = make_flats(society, ["1"])[0]
        resident = make_resident(society, flat, "9500000001")
        admin = make_user("9500000002")
        make_member(admin, Roles.society_admin, society)

        def post(user, path, body):
            return client_for(access_token_for(user)).post(BASE + path, body, format="json").json()

        with override_settings(PRIVATE_MEDIA_ROOT=folder):
            category = post(admin, "categories/", {"society_id": society.pk, "name": "C"})["data"]["categoryId"]
            provider = post(admin, "", {
                "society_id": society.pk, "business_name": "B", "contact_person": "P", "phone": "9700000001",
            })["data"]["providerId"]
            service = post(admin, f"{provider}/services/", {"category_id": category, "name": "S"})["data"]
            body = {"service_id": service["serviceId"], "flat_id": flat.pk}
            pk = post(resident, "bookings/", body)["data"]["bookingId"]
            worker = ServiceBooking.objects.get(pk=pk).provider.user
            # Tokens are made first: only the two requests run side by side.
            clients = [(client_for(access_token_for(worker)), "accept"),
                       (client_for(access_token_for(resident)), "cancel")]
            results, barrier = {}, threading.Barrier(2)

            def run(client, action):
                barrier.wait()
                try:
                    url = f"{BASE}bookings/{pk}/{action}/"
                    results[action] = client.post(url, {}, format="json").status_code
                finally:
                    connection.close()

            threads = [threading.Thread(target=run, args=pair) for pair in clients]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        # Cancelling an accepted booking is allowed, so the cancel always lands.
        self.assertEqual(results["cancel"], 200)
        self.assertIn(results["accept"], (200, 409))
        self.assertEqual(ServiceBooking.objects.get(pk=pk).status, "cancelled")
