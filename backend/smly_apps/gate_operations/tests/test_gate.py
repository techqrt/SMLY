import datetime as dt
from io import StringIO
from unittest import mock
from zoneinfo import ZoneInfo

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import DatabaseError
from django.utils import timezone
from rest_framework.test import APIClient

from smly.constants import Roles
from smly_apps.archive.models import ArchivedRecord
from smly_apps.audit.models import AuditLog
from smly_apps.common.pagination import GetAll, apply_list_params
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


class BreakTestFixes(GateTestCase):
    def age(self, model, pk, **earlier):
        row = model.objects.get(pk=pk)
        stamps = {name: (getattr(row, name) - dt.timedelta(**earlier)) for name in ("created_at",)}
        model.objects.filter(pk=pk).update(**stamps)

    def keyed(self, path, body, key, expected):
        client = client_for(access_token_for(self.watch))
        return self.data(client.post(path, body, format="json", HTTP_IDEMPOTENCY_KEY=key), expected)

    def test_requests_and_approvals_lapse(self):
        waiting, approved = self.visit()["visitId"], self.visit(name="B")
        self.act(approved, "approve", self.resident)
        parcel = self.delivery()["deliveryId"]
        goods = self.movement()["movementId"]
        for model, pk in ((Visit, waiting), (Visit, approved["visitId"]), (Delivery, parcel), (MaterialMovement, goods)):
            self.age(model, pk, hours=13)
        self.api(self.resident, "post", f"{waiting}/approve/", {}, 409)
        self.act(approved, "check-in", expected=409)
        self.step("deliveries", parcel, "approve", self.resident, 409)
        self.step("material-movements", goods, "approve", self.resident, 409)
        self.assertEqual(self.api(self.resident, "get", "pending-approvals/")["totalCount"], 0)
        self.assertTrue(self.api(self.watch, "get", f"{waiting}/")["expired"])

    def test_forgotten_exits_are_closed(self):
        visit = self.visit()
        self.act(visit, "approve", self.resident)
        self.act(visit, "check-in")
        Visit.objects.filter(pk=visit["visitId"]).update(checked_in_at=timezone.now() - dt.timedelta(hours=25))
        call_command("archive_old_records", stdout=StringIO())
        row = self.api(self.watch, "get", f"{visit['visitId']}/")
        self.assertEqual((row["status"], row["closedAutomatically"]), ("checked_out", True))

    def test_the_gate_takes_back_a_wrong_entry(self):
        for kind, pk in (
            ("deliveries", self.delivery()["deliveryId"]), ("vehicles", self.vehicle()["vehicleId"]),
            ("material-movements", self.movement()["movementId"]),
        ):
            self.step(kind, pk, "cancel", self.resident, 403)
            self.assertEqual(self.step(kind, pk, "cancel")["status"], "cancelled")
            self.step(kind, pk, "cancel", expected=409)
            self.step(kind, pk, "approve", self.resident, 409)

    def test_retries_and_repeats(self):
        body = {"flat_id": self.flat.pk, "kind": "food", "person": "Rider"}
        first = self.keyed(GATE + "deliveries/", body, "k", 201)
        self.assertEqual(self.keyed(GATE + "deliveries/", body, "k", 200)["deliveryId"], first["deliveryId"])
        self.keyed(GATE + "deliveries/", {**body, "person": "Other"}, "k", 409)
        self.visit(phone="+919811111111")
        self.visit(phone="+919811111111", expected=409)
        self.visit(phone="+919811111111", confirm=True)
        for _ in range(3):
            self.act(self.visit(name="Seller"), "reject", self.resident)
        self.visit(name="seller", expected=409)

    def test_pass_times_are_local_and_checked_again_at_entry(self):
        start = (timezone.now() - dt.timedelta(hours=1)).astimezone(ZoneInfo("Asia/Kolkata")).replace(tzinfo=None)
        invitation = self.invite(
            valid_from=start.isoformat(), valid_until=(start + dt.timedelta(hours=3)).isoformat()
        )
        self.verify(invitation["code"])
        visit = self.visit(code=invitation["code"])
        self.api(self.watch, "patch", f"{visit['visitId']}/", {"cancelled": True})
        visit = self.visit(code=invitation["code"])
        self.api(self.resident, "post", f"pre-approvals/{invitation['invitationId']}/revoke/", {})
        self.act(visit, "check-in", expected=409)

    def test_someone_who_joins_later_sees_the_live_pass(self):
        invitation = self.invite(single_use=False, days=30)["invitationId"]
        later = make_resident(self.green, self.second, "9400000009")
        Occupancy.objects.filter(resident__user=later).update(
            flat=self.flat, relation="family", can_approve_visitors=True,
            sponsor=Occupancy.objects.get(flat=self.flat, relation="owner"),
        )
        listed = self.api(later, "get", "pre-approvals/")["data"]
        self.assertEqual([row["invitationId"] for row in listed], [invitation])
        self.api(later, "post", f"pre-approvals/{invitation}/revoke/", {})

    def test_the_gate_names_the_collector(self):
        pk = self.delivery()["deliveryId"]
        self.step("deliveries", pk, "leave-at-gate")
        self.step("deliveries", pk, "confirm-received", expected=400)
        row = self.gate(self.watch, "post", f"deliveries/{pk}/confirm-received/", {"collected_by": "Neighbour"})
        self.assertEqual((row["collectedBy"], row["confirmedBy"]), ("Neighbour", "Ravi"))
        seen = self.gate(self.resident, "get", f"deliveries/{pk}/")
        self.assertEqual(seen["collectedBy"], "Neighbour")
        self.assertNotIn("confirmedBy", seen)

    def test_an_admin_hides_a_photo_and_a_document(self):
        visit = self.visit()["visitId"]
        self.upload(f"{visit}/upload-photo/")
        document = self.upload(f"{visit}/upload-document/")["documentId"]
        reason = {"reason": "Private"}
        for path in (f"{visit}/photo/hide/", f"{visit}/documents/{document}/hide/"):
            self.api(self.watch, "post", path, reason, 403)
            self.api(self.admin, "post", path, reason)
            self.api(self.admin, "post", path, reason, 409)
        row = self.api(self.admin, "get", f"{visit}/")
        self.assertEqual((row["hasPhoto"], row["documents"]), (False, []))
        self.api(self.admin, "get", f"{visit}/photo/", expected=404)
        self.api(self.admin, "get", f"{visit}/documents/{document}/", expected=404)

    def test_goods_are_recorded_as_moved_once(self):
        pk = self.movement()["movementId"]
        self.step("material-movements", pk, "moved", expected=409)
        self.step("material-movements", pk, "approve", self.resident)
        self.assertIsNotNone(self.step("material-movements", pk, "moved")["movedAt"])
        self.step("material-movements", pk, "moved", expected=409)
        self.step("material-movements", pk, "cancel", expected=409)

    def test_date_filters_use_the_societys_day(self):
        visit = self.visit()["visitId"]
        Visit.objects.filter(pk=visit).update(created_at=dt.datetime(2026, 3, 1, 20, 0, tzinfo=dt.UTC))
        count = lambda day: self.api(self.watch, "get", f"?from_date={day}&to_date={day}")["totalCount"]
        self.assertEqual((count("2026-03-02"), count("2026-03-01")), (1, 0))
        # Meetings and worker entries filter a stored moment by its date: the same rule.
        day = dt.datetime(2026, 3, 2, tzinfo=dt.UTC)
        params = GetAll(
            values="", page_num=1, limit=10, sort_by="", sort_order="asc", filter_key="", filter_value="",
            search_key="", from_date=day, to_date=day.replace(hour=23),
        )
        self.assertEqual(apply_list_params(Visit.objects.all(), params, date_field="created_at__date").count(), 1)

    def test_archive_trouble_is_said_plainly(self):
        with mock.patch("smly_apps.archive.views.paginate", side_effect=DatabaseError):
            self.api(self.admin, "get", f"archive/?society_id={self.green.pk}", expected=503)
        visit = self.visit()["visitId"]
        self.upload(f"{visit}/upload-photo/")
        Visit.objects.filter(pk=visit).update(photo="visitors/gone.png")
        url = self.api(self.watch, "get", f"{visit}/photo/")["url"]
        self.assertEqual(APIClient().get(url).status_code, 404)

