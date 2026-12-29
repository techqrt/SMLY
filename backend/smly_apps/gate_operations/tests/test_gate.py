import datetime as dt
from io import StringIO
from unittest import mock

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.utils import timezone
from rest_framework.test import APIClient

from smly.constants import Roles
from smly_apps.archive.models import ArchivedRecord
from smly_apps.audit.models import AuditLog
from smly_apps.gate_operations.models import Delivery, MaterialMovement, VehicleEntry
from smly_apps.residents.models import Occupancy
from smly_apps.testsupport.factories import access_token_for, make_member, make_user
from smly_apps.testsupport.push import MemoryPushSender
from smly_apps.visitors.models import Visit, VisitDocument
from smly_apps.visitors.tests.test_visitors import PNG, VisitorTestCase, client_for, make_resident

GATE = "/api/v1/gate-operations/"


class GateTestCase(VisitorTestCase):
    def gate(self, user, method, path, body=None, expected=200):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.call(user, method, GATE + path, body)
        return self.data(response, expected)

    def delivery(self, expected=201, user=None, **changes):
        body = {"flat_id": self.flat.pk, "kind": "food", "person": "Rider", "company": "Zed", **changes}
        return self.gate(user or self.watch, "post", "deliveries/", body, expected)

    def vehicle(self, expected=201, user=None, plate="MH 12-ab 1234", **changes):
        body = {"flat_id": self.flat.pk, "plate": plate, "vehicle_type": "car", **changes}
        return self.gate(user or self.watch, "post", "vehicles/", body, expected)

    def movement(self, expected=201, user=None, **changes):
        body = {"flat_id": self.flat.pk, "direction": "out", "items": "Sofa", **changes}
        return self.gate(user or self.watch, "post", "material-movements/", body, expected)

    def step(self, kind, row_id, action, user=None, expected=200):
        return self.gate(user or self.watch, "post", f"{kind}/{row_id}/{action}/", {}, expected)


class DeliveryTests(GateTestCase):
    def test_entry_exit_and_receipt(self):
        self.device(self.resident, "phone-r")
        row = self.delivery()
        pk = row["deliveryId"]
        self.assertEqual(MemoryPushSender.sent[-1]["data"]["deliveryId"], str(pk))
        self.step("deliveries", pk, "check-out", expected=409)
        self.step("deliveries", pk, "check-in", expected=409)
        self.step("deliveries", pk, "confirm-received", self.resident, 409)
        for user in (self.watch, self.admin, self.rwp):
            self.step("deliveries", pk, "approve", user, 403)
        self.step("deliveries", pk, "approve", self.neighbour, 404)
        self.assertEqual(self.step("deliveries", pk, "approve", self.resident)["status"], "approved")
        self.step("deliveries", pk, "reject", self.resident, 409)
        self.assertEqual(self.step("deliveries", pk, "check-in")["status"], "checked_in")
        self.step("deliveries", pk, "check-in", expected=409)
        self.step("deliveries", pk, "check-out")
        self.step("deliveries", pk, "confirm-received", self.neighbour, 404)
        got = self.step("deliveries", pk, "confirm-received", self.resident)
        self.assertIsNotNone(got["receivedAt"])
        self.assertNotIn("registeredBy", got)
        self.step("deliveries", pk, "confirm-received", expected=409)
        second = self.delivery()["deliveryId"]
        self.step("deliveries", second, "reject", self.resident)
        self.step("deliveries", second, "check-in", expected=409)

    def test_left_at_the_gate_needs_no_approval(self):
        sponsor = Occupancy.objects.get(flat=self.flat)
        family = make_resident(self.green, self.second, "9400000003")
        Occupancy.objects.filter(resident__user=family).update(flat=self.flat, relation="family", sponsor=sponsor)
        self.device(self.resident, "phone-r")
        self.device(family, "phone-f")
        pk = self.delivery()["deliveryId"]
        # Asked to approve: only those who may. Told it is waiting: the whole family.
        self.assertEqual({sent["token"] for sent in MemoryPushSender.sent}, {"phone-r"})
        MemoryPushSender.sent = []
        self.step("deliveries", pk, "leave-at-gate", self.resident, 403)
        got = self.step("deliveries", pk, "leave-at-gate")
        self.assertEqual(got["status"], "left_at_gate")
        self.assertIn("waiting at the gate", MemoryPushSender.sent[-1]["body"])
        self.assertEqual({sent["token"] for sent in MemoryPushSender.sent}, {"phone-r", "phone-f"})
        for action in ("check-in", "check-out", "leave-at-gate"):
            self.step("deliveries", pk, action, expected=409)
        self.step("deliveries", pk, "approve", self.resident, 409)
        self.assertIsNotNone(self.step("deliveries", pk, "confirm-received", self.resident)["receivedAt"])
        rejected = self.delivery()["deliveryId"]
        self.step("deliveries", rejected, "reject", self.resident)
        self.step("deliveries", rejected, "leave-at-gate", expected=409)

    def test_an_empty_flat_receives_nothing(self):
        Occupancy.objects.filter(flat=self.flat).update(end_date=timezone.now().date())
        self.delivery(expected=409)
        self.vehicle(expected=409)

    def test_who_and_where(self):
        row = self.delivery()
        for user in (self.owner, self.nobody):
            for path in ("deliveries/", "vehicles/", "material-movements/"):
                self.gate(user, "get", path, expected=403)
            self.delivery(user=user, expected=403)
        self.delivery(user=self.resident, expected=403)
        self.delivery(user=self.admin, expected=403)
        self.assertEqual(self.gate(self.resident, "get", "deliveries/")["totalCount"], 1)
        self.assertEqual(self.gate(self.neighbour, "get", "deliveries/")["totalCount"], 0)
        self.gate(self.neighbour, "get", f"deliveries/{row['deliveryId']}/", expected=404)
        other = make_user("9100000009")
        make_member(other, Roles.guard, self.blue)
        self.gate(other, "get", f"deliveries/{row['deliveryId']}/", expected=404)
        self.delivery(user=other, expected=404)
        self.step("deliveries", row["deliveryId"], "check-in", other, 404)


class VehicleTests(GateTestCase):
    def test_one_number_is_inside_once(self):
        first, second = self.vehicle(), self.vehicle(plate="mh12ab1234")
        self.assertEqual((first["plate"], second["plate"]), ("MH12AB1234", "MH12AB1234"))
        self.assertEqual(first["status"], "pending")
        self.step("vehicles", first["vehicleId"], "check-out", expected=409)
        self.step("vehicles", first["vehicleId"], "check-in", expected=409)
        for row in (first, second):
            self.step("vehicles", row["vehicleId"], "approve", self.watch, 403)
            self.step("vehicles", row["vehicleId"], "approve", self.neighbour, 404)
            self.step("vehicles", row["vehicleId"], "approve", self.resident)
        self.step("vehicles", first["vehicleId"], "check-in")
        self.step("vehicles", second["vehicleId"], "check-in", expected=409)
        self.step("vehicles", first["vehicleId"], "check-out")
        self.step("vehicles", second["vehicleId"], "check-in")
        self.vehicle(plate="??", expected=400)
        self.assertEqual(self.gate(self.watch, "get", "vehicles/?filter_key=plate&filter_value=MH12AB1234")
                         ["totalCount"], 2)

    def test_a_visitors_vehicle_waits_for_the_answer(self):
        visit = self.visit()
        self.vehicle(visit_id=visit["visitId"], flat_id=self.second.pk, expected=404)
        row = self.vehicle(visit_id=visit["visitId"])
        self.step("vehicles", row["vehicleId"], "check-in", expected=409)
        self.step("vehicles", row["vehicleId"], "approve", self.resident, 409)
        self.act(visit, "approve", self.resident)
        self.assertEqual(self.gate(self.watch, "get", f"vehicles/{row['vehicleId']}/")["status"], "approved")
        self.assertEqual(self.step("vehicles", row["vehicleId"], "check-in")["status"], "approved")

    def test_photo(self):
        pk = self.vehicle()["vehicleId"]
        client = client_for(access_token_for(self.watch))
        url = f"{GATE}vehicles/{pk}/upload-photo/"
        bad = client.post(url, {"file": SimpleUploadedFile("a.png", b"nope")}, format="multipart")
        self.data(bad, 400)
        self.data(client.post(url, {"file": SimpleUploadedFile("a.png", PNG)}, format="multipart"), 201)
        link = self.gate(self.resident, "get", f"vehicles/{pk}/photo/")["url"]
        self.gate(self.neighbour, "get", f"vehicles/{pk}/photo/", expected=404)
        self.assertEqual(b"".join(APIClient().get(link).streaming_content), PNG)


class ResidentVehicleTests(GateTestCase):
    def add(self, user=None, expected=201, **changes):
        body = {"flat_id": self.flat.pk, "plate": "mh 12 AB 1234", "vehicle_type": "car", **changes}
        return self.gate(user or self.resident, "post", "resident-vehicles/", body, expected)

    def test_own_vehicle_enters_without_asking(self):
        own = self.add()
        self.add(expected=409)
        row = self.vehicle()
        self.assertEqual((row["status"], row["residentVehicleId"]), ("approved", own["residentVehicleId"]))
        self.step("vehicles", row["vehicleId"], "check-in")
        # The same number at another flat is still a stranger there.
        self.assertEqual(self.vehicle(flat_id=self.second.pk)["status"], "pending")

    def test_who_may_add_and_remove(self):
        for user in (self.watch, self.admin):
            self.add(user, 403)
        self.add(self.neighbour, 404)
        pk = self.add()["residentVehicleId"]
        row = self.vehicle()["vehicleId"]
        count = lambda user: self.gate(user, "get", "resident-vehicles/")["totalCount"]
        self.assertEqual((count(self.resident), count(self.neighbour), count(self.watch)), (1, 0, 1))
        self.gate(self.neighbour, "post", f"resident-vehicles/{pk}/remove/", {}, 404)
        self.gate(self.resident, "post", f"resident-vehicles/{pk}/remove/", {})
        self.assertEqual(count(self.watch), 0)
        self.step("vehicles", row, "check-in", expected=409)
        self.assertEqual(self.vehicle()["status"], "pending")

    def test_registration_ends_when_the_resident_leaves(self):
        self.add()
        row = self.vehicle()["vehicleId"]
        Occupancy.objects.filter(flat=self.flat).update(end_date=timezone.now().date())
        self.step("vehicles", row, "check-in", expected=409)
        self.assertEqual(self.gate(self.watch, "get", "resident-vehicles/")["totalCount"], 0)


class MovementTests(GateTestCase):
    def test_only_the_flat_answers(self):
        self.device(self.resident, "phone-r")
        pk = self.movement()["movementId"]
        self.assertEqual(MemoryPushSender.sent[-1]["token"], "phone-r")
        for user in (self.watch, self.admin, self.rwp):
            self.step("material-movements", pk, "approve", user, 403)
        self.step("material-movements", pk, "approve", self.neighbour, 404)
        self.assertEqual(self.step("material-movements", pk, "approve", self.resident)["status"], "approved")
        self.step("material-movements", pk, "reject", self.resident, 409)
        self.assertEqual(self.gate(self.watch, "get", f"material-movements/{pk}/")["status"], "approved")
        Occupancy.objects.filter(flat=self.flat).update(end_date=timezone.now().date())
        self.movement(expected=409)


class OcrTests(VisitorTestCase):
    def test_not_set_up(self):
        self.api(self.watch, "post", "extract-details/", {}, 503)
        self.api(self.resident, "post", "extract-details/", {}, 403)


class ArchiveTests(GateTestCase):
    databases = {"default", "archive"}

    def fill(self) -> dict:
        visit = self.visit()
        self.upload(f"{visit['visitId']}/upload-photo/")
        self.upload(f"{visit['visitId']}/upload-document/", b"%PDF-1.4 id")
        self.act(visit, "approve", self.resident)
        vehicle = self.vehicle(visit_id=visit["visitId"])
        self.delivery()
        self.movement()
        return {"visit": visit["visitId"], "vehicle": vehicle["vehicleId"]}

    def age(self, days=31):
        for model in (Visit, Delivery, VehicleEntry, MaterialMovement):
            model.objects.update(created_at=timezone.now() - dt.timedelta(days=days))

    def search(self, user=None, query="", expected=200, society=None):
        url = f"archive/?society_id={(society or self.green).pk}{query}"
        return self.api(user or self.admin, "get", url, expected=expected)

    def test_old_records_move_with_their_files(self):
        self.fill()
        self.age(29)
        call_command("archive_old_records", stdout=StringIO())
        self.assertFalse(ArchivedRecord.objects.exists())
        self.age()
        call_command("archive_old_records", stdout=StringIO())
        self.assertEqual(ArchivedRecord.objects.count(), 3)
        self.assertEqual((Visit.objects.count(), VisitDocument.objects.count(), Delivery.objects.count()), (0, 0, 0))
        self.assertEqual(MaterialMovement.objects.count(), 1)

        found = self.search(query="&search_key=kumar")["data"]
        self.assertEqual([(r["kind"], r["flatNumber"], r["name"]) for r in found], [("visit", "101", "Courier Kumar")])
        self.assertEqual(found[0]["details"]["registered_by_name"], "Ravi")
        self.assertEqual(found[0]["files"], [{"index": 0, "type": "photo"}, {"index": 1, "type": "document"}])
        self.assertEqual(self.search(query="&filter_key=plate&filter_value=MH12AB1234")["totalCount"], 1)
        link = self.api(self.admin, "get", f"archive/{found[0]['recordId']}/files/1/")["url"]
        self.assertEqual(b"".join(APIClient().get(link).streaming_content), b"%PDF-1.4 id")
        self.assertTrue(AuditLog.objects.filter(action="archive_searched", actor=self.admin).exists())
        self.assertTrue(AuditLog.objects.filter(action="archive_file_opened", actor=self.admin).exists())
        self.api(self.admin, "get", f"archive/{found[0]['recordId']}/files/9/", expected=404)
        for user in (self.watch, self.resident):
            self.search(user, expected=403)
        other = make_user("9100000009")
        make_member(other, Roles.society_admin, self.blue)
        self.search(other, expected=404)
        self.api(other, "get", f"archive/{found[0]['recordId']}/files/0/", expected=404)

    def test_whoever_is_inside_stays(self):
        ids = self.fill()
        self.step("vehicles", ids["vehicle"], "check-in")
        self.age()
        call_command("archive_old_records", stdout=StringIO())
        # The vehicle is inside, so it and the visit it belongs to stay.
        self.assertEqual((VehicleEntry.objects.count(), Visit.objects.count(), Delivery.objects.count()), (1, 1, 0))

    def test_an_uncollected_parcel_stays(self):
        pk = self.delivery()["deliveryId"]
        self.step("deliveries", pk, "leave-at-gate")
        self.age()
        call_command("archive_old_records", stdout=StringIO())
        self.assertEqual(Delivery.objects.count(), 1)
        self.step("deliveries", pk, "confirm-received", self.resident)
        call_command("archive_old_records", stdout=StringIO())
        self.assertEqual(Delivery.objects.count(), 0)

    def test_stopping_halfway_loses_nothing(self):
        self.visit()
        self.age()
        with mock.patch.object(Visit, "delete", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            call_command("archive_old_records", stdout=StringIO())
        self.assertEqual((Visit.objects.count(), ArchivedRecord.objects.count()), (1, 1))
        call_command("archive_old_records", stdout=StringIO())
        self.assertEqual((Visit.objects.count(), ArchivedRecord.objects.count()), (0, 1))
