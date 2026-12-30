import datetime as dt
import threading

from django.db import connection
from django.test import TransactionTestCase

from smly_apps.amenities.models import AmenityBooking
from smly_apps.amenities.slots import busy_times, free_times
from smly_apps.community.tests.test_posts import CommunityTestCase
from smly_apps.finance.models import Fund
from smly_apps.maintenance.models import Bill, ChargeCategory
from smly_apps.organizations.dates import today
from smly_apps.payments.tests.test_payments import make_resident
from smly_apps.residents.models import Occupancy

BASE = "/api/v1/amenities/"


class AmenityTestCase(CommunityTestCase):
    def setUp(self):
        super().setUp()
        self.fund = Fund.objects.create(society=self.green, name="Maintenance", fund_type="maintenance")
        self.category = ChargeCategory.objects.create(society=self.green, name="Amenity")
        self.hall = self.amenity()
        self.day = (today(self.green) + dt.timedelta(days=2)).isoformat()

    def am(self, user, method, path="", body=None, expected=200):
        with self.captureOnCommitCallbacks(execute=True):
            return self.data(self.call(user, method, BASE + path, body), expected)

    def amenity(self, expected=201, user=None, **changes):
        body = {
            "society_id": self.green.pk, "name": "Hall", "opens_at": "09:00", "closes_at": "21:00",
            "max_minutes": 180, "fee": "500.00", "fund_id": self.fund.pk, "category_id": self.category.pk,
            **changes,
        }
        return self.am(user or self.admin, "post", "", body, expected)

    def book(self, user=None, start="10:00", end="12:00", expected=201, amenity=None, flat=None, **changes):
        body = {
            "amenity_id": (amenity or self.hall)["amenityId"], "flat_id": (flat or self.flat).pk,
            "date": self.day, "start_time": start, "end_time": end, **changes,
        }
        return self.am(user or self.tenant, "post", "bookings/", body, expected)

    def do(self, booking, action, user=None, body=None, expected=200):
        path = f"bookings/{booking['amenityBookingId']}/{action}/"
        return self.am(user or self.admin, "post", path, body or {}, expected)

    def bill(self, booking) -> Bill:
        return Bill.objects.get(pk=booking["billId"])


class BookingTests(AmenityTestCase):
    def test_approval_raises_the_bill_once(self):
        booking = self.book()
        self.assertEqual((booking["status"], booking["billId"], booking["fee"]), ("pending", None, "500.00"))
        self.assertEqual(self.told(self.admin), ["booking_amenity_requested"])
        self.assertEqual(Bill.objects.count(), 0)
        self.do(booking, "approve", self.tenant, expected=403)
        approved = self.do(booking, "approve")
        self.assertEqual(str(self.bill(approved).charges_total), "500.00")
        self.assertIn("booking_amenity_approved", self.told(self.tenant))
        self.do(booking, "approve", expected=409)
        self.assertEqual(Bill.objects.count(), 1)

    def test_owner_and_tenant_both_book_and_see(self):
        mine = self.book()
        theirs = self.book(self.resident, "14:00", "15:00")
        for user in (self.tenant, self.resident):
            found = self.am(user, "get", "bookings/")["data"]
            self.assertEqual(
                {row["amenityBookingId"] for row in found},
                {mine["amenityBookingId"], theirs["amenityBookingId"]},
            )
            self.assertNotIn("bookedBy", found[0])
        self.assertEqual(self.am(self.neighbour, "get", "bookings/")["totalCount"], 0)
        self.book(self.neighbour, expected=404)
        self.book(self.watch, expected=403)
        # One who did not book does not cancel.
        self.do(mine, "cancel", self.resident, expected=404)

    def test_a_new_occupant_does_not_see_earlier_bookings(self):
        self.book()
        later = make_resident(self.green, self.flat, "9400000005", "tenant")
        Occupancy.objects.filter(resident__user=later).update(start_date=dt.date(2099, 1, 1))
        self.assertEqual(self.am(later, "get", "my-bookings/")["totalCount"], 0)

    def test_instant_booking_and_cancelling(self):
        gym = self.amenity(name="Gym", needs_approval=False)
        booking = self.book(amenity=gym)
        self.assertEqual(booking["status"], "approved")
        self.assertEqual(self.do(booking, "cancel", self.tenant)["status"], "cancelled")
        self.assertEqual(self.bill(booking).status, "cancelled")
        self.do(booking, "cancel", self.tenant, expected=409)
        paid = self.book(amenity=gym)
        self.data(self.call(
            self.admin, "post", f"/api/v1/maintenance/bills/{paid['billId']}/payments/",
            {"amount": "500.00", "method": "cash"}, HTTP_IDEMPOTENCY_KEY="pay-1",
        ), 201)
        self.do(paid, "cancel")
        self.assertEqual(self.bill(paid).status, "paid")
        self.assertIn("booking_amenity_cancelled", self.told(self.tenant))

    def test_free_and_admin_bookings(self):
        lawn = self.amenity(name="Lawn", fee="0", fund_id=None, category_id=None)
        booking = self.book(self.admin, amenity=lawn)
        self.assertEqual((booking["status"], booking["billId"]), ("approved", None))

    def test_limits(self):
        self.book(start="08:00", expected=400)
        self.book(end="22:00", expected=400)
        self.book(start="10:00", end="14:00", expected=400)
        self.book(start="12:00", end="11:00", expected=400)
        self.book(expected=400, date="2000-01-01")
        self.book(expected=400, date=(today(self.green) + dt.timedelta(days=31)).isoformat())
        self.am(self.admin, "delete", f"{self.hall['amenityId']}/")
        self.book(expected=409)
        self.assertEqual(self.am(self.tenant, "get")["totalCount"], 0)

    def test_places_run_out(self):
        first = self.book(start="10:00", end="12:00")
        self.book(self.resident, "11:00", "13:00", expected=409)
        self.book(self.resident, "12:00", "13:00")
        free = self.am(self.tenant, "get", f"{self.hall['amenityId']}/availability/?date={self.day}")["free"]
        self.assertEqual(
            free, [{"startTime": "09:00", "endTime": "10:00"}, {"startTime": "13:00", "endTime": "21:00"}]
        )
        self.do(first, "reject", body={"reason": "Painting"})
        self.book(self.resident, "10:00", "11:00")
        self.am(self.admin, "patch", f"{self.hall['amenityId']}/", {"capacity": 2})
        self.book(start="10:30", end="11:00")
        self.book(start="10:00", end="11:00", expected=409)

    def test_the_admin_moves_a_booking(self):
        booking = self.book()
        path = f"bookings/{booking['amenityBookingId']}/"
        body = {"date": self.day, "start_time": "15:00", "end_time": "16:00"}
        self.am(self.tenant, "patch", path, body, 403)
        self.assertNotEqual(self.am(self.admin, "patch", path, body)["startsAt"], booking["startsAt"])

    def test_amenity_setup_is_checked(self):
        self.amenity(user=self.tenant, expected=403)
        self.amenity(society_id=self.blue.pk, expected=404)
        self.amenity(name="Pool", fund_id=None, expected=400)
        self.amenity(name="Pool", closes_at="09:00", expected=400)
        self.amenity(expected=409)
        blue = Fund.objects.create(society=self.blue, name="Blue", fund_type="maintenance")
        self.amenity(name="Pool", fund_id=blue.pk, expected=404)
        self.assertNotIn("fundId", self.am(self.tenant, "get", f"{self.hall['amenityId']}/"))


class SlotTests(TransactionTestCase):
    serialized_rollback = True

    def test_room(self):
        self.assertEqual(busy_times([(1, 3), (3, 5)], 1), [(1, 5)])
        self.assertEqual(busy_times([(1, 3), (2, 4)], 2), [(2, 3)])
        self.assertEqual(free_times([(2, 3)], 1, 1, 5), [(1, 2), (3, 5)])

    def test_two_at_once_take_one_place(self):
        from smly_apps.amenities.dataclasses.request import BookRequest
        from smly_apps.amenities.models import Amenity
        from smly_apps.amenities.views.bookings import BookingView
        from smly_apps.common.tenancy import build_scope
        from smly_apps.maintenance.tests.test_maintenance import make_flats
        from smly_apps.testsupport.factories import make_society

        society = make_society("RWP", "SLOT")
        flats = make_flats(society, ["1", "2"])
        users = [make_resident(society, flat, f"940000003{n}") for n, flat in enumerate(flats)]
        hall = Amenity.objects.create(
            society=society, name="Hall", opens_at=dt.time(9), closes_at=dt.time(21), max_minutes=120
        )
        day, results, barrier = today(society) + dt.timedelta(days=1), [], threading.Barrier(2)

        def run(user, flat):
            try:
                scope = build_scope(user)
                barrier.wait()
                request = BookRequest(hall.pk, flat.pk, day, dt.time(10), dt.time(11))
                BookingView().create_extract(request, scope, user)
                results.append("booked")
            except Exception as error:
                results.append(type(error).__name__)
            finally:
                connection.close()

        threads = [threading.Thread(target=run, args=pair) for pair in zip(users, flats)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        self.assertEqual(sorted(results), ["Conflict", "booked"])
        self.assertEqual(AmenityBooking.objects.count(), 1)
