import datetime as dt

from django.utils import timezone

from smly_apps.amenities.models import Amenity, AmenityBooking
from smly_apps.community.tests.test_posts import CommunityTestCase
from smly_apps.maintenance.tests.test_maintenance import make_flats
from smly_apps.residents.models import Occupancy

BASE = "/api/v1/parking/"


class ParkingTests(CommunityTestCase):
    def setUp(self):
        super().setUp()
        # The tenant lives in the flat; the owner elsewhere.
        self.slot = self.new_slot()["slotId"]

    def pk(self, user, method, path, body=None, expected=200):
        return self.data(self.call(user, method, BASE + path, body), expected)

    def new_slot(self, number="P1", user=None, expected=201, **changes):
        body = {"society_id": self.green.pk, "number": number, "slot_type": "car", **changes}
        return self.pk(user or self.admin, "post", "slots/", body, expected)

    def allocate(self, expected=201, user=None, flat=None, slot=None, **changes):
        body = {"slot_id": slot or self.slot, "flat_id": (flat or self.flat).pk, **changes}
        return self.pk(user or self.admin, "post", "allocations/", body, expected)

    def car(self, user=None, plate="MH12AB1234", expected=201):
        body = {"flat_id": self.flat.pk, "plate": plate, "vehicle_type": "car"}
        return self.pk(user or self.tenant, "post", "vehicles/", body, expected)

    def test_one_holder_and_history(self):
        row = self.allocate()
        self.allocate(flat=self.second, expected=409)
        self.pk(self.admin, "delete", f"slots/{self.slot}/", expected=409)
        for user in (self.tenant, self.resident):
            found = self.pk(user, "get", "allocations/")["data"]
            self.assertEqual([item["allocationId"] for item in found], [row["allocationId"]])
            self.assertNotIn("allocatedBy", found[0])
        self.assertEqual(self.pk(self.neighbour, "get", "allocations/")["totalCount"], 0)
        self.pk(self.neighbour, "get", f"allocations/{row['allocationId']}/", expected=404)
        path = f"allocations/{row['allocationId']}/"
        self.assertIsNotNone(self.pk(self.admin, "delete", path)["endedAt"])
        self.pk(self.admin, "delete", path, expected=409)
        self.pk(self.tenant, "get", path, expected=404)
        self.allocate(flat=self.second)
        self.assertEqual(self.pk(self.admin, "get", "allocations/")["totalCount"], 2)

    def test_the_flats_vehicle_only(self):
        car = self.car()["residentVehicleId"]
        other = self.new_slot("P2")["slotId"]
        self.allocate(flat=self.second, resident_vehicle_id=car, expected=404)
        row = self.allocate(slot=other, resident_vehicle_id=car)
        self.assertEqual(row["plate"], "MH12AB1234")
        # Once whoever registered it has moved out, it is no longer shown.
        Occupancy.objects.filter(resident__user=self.tenant).update(end_date="2026-01-01")
        self.assertIsNone(self.pk(self.admin, "get", f"allocations/{row['allocationId']}/")["plate"])

    def test_admins_correct_and_remove_but_do_not_register(self):
        car = self.car()["residentVehicleId"]
        self.car(self.admin, "MH01ZZ1", 403)
        path = f"vehicles/{car}/"
        self.pk(self.neighbour, "patch", path, {"vehicle_type": "bike"}, 404)
        self.assertEqual(self.pk(self.admin, "patch", path, {"vehicle_type": "bike"})["vehicleType"], "bike")
        self.assertEqual(self.pk(self.watch, "get", "vehicles/")["totalCount"], 1)
        self.pk(self.watch, "delete", path, expected=404)
        self.pk(self.admin, "delete", path)
        self.assertEqual(self.pk(self.tenant, "get", "vehicles/")["totalCount"], 0)

    def test_roles_and_societies(self):
        self.assertEqual(self.pk(self.watch, "get", "slots/")["totalCount"], 1)
        self.new_slot("P9", self.watch, 403)
        self.allocate(user=self.watch, expected=403)
        self.pk(self.tenant, "get", "slots/", expected=403)
        self.new_slot("p1", expected=409)
        self.new_slot("P3", society_id=self.blue.pk, expected=404)
        self.pk(self.admin, "delete", f"slots/{self.slot}/")
        self.allocate(expected=409)
        self.allocate(starts_on="2099-01-01", slot=self.new_slot("P4")["slotId"], expected=400)

    def test_vehicles_fit_their_slot_once(self):
        car = self.car()["residentVehicleId"]
        bike = self.new_slot("B1", slot_type="bike")["slotId"]
        self.allocate(slot=bike, resident_vehicle_id=car, expected=409)
        self.allocate(resident_vehicle_id=car)
        other = self.new_slot("P2")["slotId"]
        self.allocate(slot=other, resident_vehicle_id=car, expected=409)
        self.pk(self.admin, "patch", f"slots/{self.slot}/", {"slot_type": "bike"}, 409)
        self.pk(self.tenant, "patch", f"vehicles/{car}/", {"vehicle_type": "bike"}, 409)

    def test_one_plate_one_flat(self):
        car = self.car()["residentVehicleId"]
        body = {"flat_id": self.second.pk, "plate": "mh 12 ab 1234", "vehicle_type": "car"}
        self.pk(self.neighbour, "post", "vehicles/", body, 409)
        self.car(plate="--", expected=400)
        for term in ("search_key=MH%2012-AB", "filter_key=plate&filter_value=mh-12-ab-1234"):
            self.assertEqual(self.pk(self.watch, "get", f"vehicles/?{term}")["totalCount"], 1)
        self.assertEqual(self.pk(self.watch, "get", "vehicles/?search_key=-")["totalCount"], 0)
        self.pk(self.admin, "delete", f"vehicles/{car}/")
        self.assertIn("vehicle_registration_removed", self.told(self.tenant))
        self.pk(self.neighbour, "post", "vehicles/", body, 201)

    def test_a_flat_with_a_booking_is_kept(self):
        amenity = Amenity.objects.create(
            society=self.green, name="Hall", opens_at=dt.time(9), closes_at=dt.time(21), max_minutes=60
        )
        flat = make_flats(self.green, ["E1"])[0]
        start = timezone.now() + dt.timedelta(days=1)
        AmenityBooking.objects.create(
            society=self.green, amenity=amenity, flat=flat, booked_by=self.admin, status="approved",
            starts_at=start, ends_at=start + dt.timedelta(hours=1),
        )
        self.data(self.call(self.admin, "delete", f"/api/v1/units/flats/{flat.pk}/"), 409)
