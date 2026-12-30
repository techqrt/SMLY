from importlib import import_module

from django.apps import apps
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone
from rest_framework.test import APIClient

from smly.constants import Roles
from smly_apps.access.models import Membership
from smly_apps.accounts.models import UserSession
from smly_apps.accounts.sessions import SessionService
from smly_apps.notifications.consumers import allowed_groups
from smly_apps.notifications.events import COMPLAINTS
from smly_apps.residents.models import Occupancy
from smly_apps.staff.models import Staff
from smly_apps.testsupport.factories import access_token_for, make_member, make_user
from smly_apps.testsupport.push import MemoryPushSender
from smly_apps.visitors.tests.test_visitors import PNG, VisitorTestCase, client_for

BASE = "/api/v1/complaints/"


class ComplaintTestCase(VisitorTestCase):
    def setUp(self):
        super().setUp()
        self.category = self.cp(
            self.admin, "post", "categories/", {"society_id": self.green.pk, "name": "Water"}, 201
        )["categoryId"]
        hired = self.data(self.call(self.admin, "post", "/api/v1/users/staff/", {
            "society_id": self.green.pk, "name": "Mohan", "phone": "9800000001", "staff_type": "maintenance",
        }), 201)
        self.staff_id, self.worker = hired["staffId"], type(self.admin).objects.get(pk=hired["userId"])

    def cp(self, user, method, path="", body=None, expected=200):
        with self.captureOnCommitCallbacks(execute=True):
            return self.data(self.call(user, method, BASE + path, body), expected)

    def raise_one(self, user=None, expected=201, **changes):
        body = {
            "society_id": self.green.pk, "category_id": self.category, "title": "Leak",
            "description": "Pipe leaks", "flat_id": self.flat.pk, **changes,
        }
        return self.cp(user or self.resident, "post", "", body, expected)

    def do(self, pk, action, user=None, body=None, expected=200):
        return self.cp(user or self.admin, "post", f"{pk}/{action}/", body or {}, expected)

    def count(self, user, path="") -> int:
        return self.cp(user, "get", path)["totalCount"]

    def given(self) -> int:
        pk = self.raise_one()["complaintId"]
        self.do(pk, "assign", body={"staff_id": self.staff_id})
        return pk


class LifecycleTests(ComplaintTestCase):
    def test_work_goes_to_review_and_is_rated(self):
        self.device(self.admin, "phone-a")
        self.device(self.worker, "phone-w")
        pk = self.raise_one()["complaintId"]
        self.assertEqual(MemoryPushSender.sent[-1]["token"], "phone-a")
        self.do(pk, "start", self.worker, expected=404)
        self.do(pk, "assign", body={"staff_id": self.staff_id})
        self.assertIn("phone-w", {sent["token"] for sent in MemoryPushSender.sent})
        self.assertEqual(self.count(self.worker, "my-assignments/"), 1)
        self.do(pk, "complete", self.worker, expected=409)
        self.do(pk, "start", self.worker)
        self.assertEqual(self.do(pk, "complete", self.worker, {"note": "Washer"})["status"], "in_review")
        self.do(pk, "feedback", self.resident, {"rating": 5}, 409)
        self.do(pk, "confirm", self.worker, expected=403)
        self.do(pk, "send-back", body={}, expected=400)
        self.assertEqual(self.do(pk, "send-back", body={"note": "Still drips"})["status"], "in_progress")
        self.do(pk, "complete", self.worker)
        self.assertEqual(self.do(pk, "confirm")["status"], "completed")
        self.do(pk, "feedback", self.neighbour, {"rating": 1}, 404)
        self.assertEqual(self.do(pk, "feedback", self.resident, {"rating": 4})["rating"], 4)
        self.do(pk, "feedback", self.resident, {"rating": 4}, 409)
        again = self.do(pk, "reopen", self.resident, {"note": "Back again"})
        self.assertEqual((again["status"], again["rating"], again["assigneeType"]), ("pending", None, None))
        actions = [e["action"] for e in self.cp(self.admin, "get", f"{pk}/history/?limit=50")["data"]]
        self.assertEqual(actions[-3:], ["completed", "rated", "reopened"])
        shown = self.cp(self.resident, "get", f"{pk}/history/?limit=50")["data"]
        self.assertNotIn("by", shown[0])
        self.assertNotIn("Still drips", [e["note"] for e in shown])

    def test_an_admins_own_completion_needs_no_review(self):
        pk = self.raise_one()["complaintId"]
        self.do(pk, "assign", body={"admin_id": self.admin.pk})
        self.do(pk, "start")
        self.assertEqual(self.do(pk, "complete")["status"], "completed")

    def test_change_cancel_and_reject(self):
        pk = self.raise_one()["complaintId"]
        self.cp(self.resident, "patch", f"{pk}/", {"priority": "high"})
        self.do(pk, "assign", body={"staff_id": self.staff_id})
        self.cp(self.resident, "patch", f"{pk}/", {"title": "x"}, 409)
        self.cp(self.worker, "delete", f"{pk}/", expected=404)
        self.assertEqual(self.cp(self.resident, "delete", f"{pk}/")["status"], "cancelled")
        other = self.raise_one()["complaintId"]
        self.do(other, "reject", body={}, expected=400)
        self.assertEqual(self.do(other, "reject", body={"note": "Not ours"})["status"], "rejected")
        self.do(other, "assign", body={"staff_id": self.staff_id}, expected=409)

    def test_assign_needs_one_person_of_this_society(self):
        pk = self.raise_one()["complaintId"]
        self.do(pk, "assign", body={}, expected=400)
        self.do(pk, "assign", body={"staff_id": self.staff_id, "admin_id": self.admin.pk}, expected=400)
        for body in ({"admin_id": self.resident.pk}, {"staff_id": 999999}, {"provider_id": 999999}):
            self.do(pk, "assign", body=body, expected=404)
        self.do(pk, "assign", self.resident, {"staff_id": self.staff_id}, 403)

    def test_leaving_returns_the_work(self):
        pk = self.given()
        self.data(self.call(self.admin, "delete", f"/api/v1/users/staff/{self.staff_id}/"))
        row = self.cp(self.admin, "get", f"{pk}/")
        self.assertEqual((row["status"], row["assignedStaffId"]), ("pending", None))
        self.cp(self.worker, "get", expected=403)

    def test_a_provider_is_assigned_and_removed(self):
        provider = self.data(self.call(self.admin, "post", "/api/v1/service-providers/", {
            "society_id": self.green.pk, "business_name": "Raju Works", "contact_person": "Raju",
            "phone": "9700000001",
        }), 201)["providerId"]
        worker = type(self.admin).objects.get(phone__endswith="9700000001")
        pk = self.raise_one()["complaintId"]
        self.do(pk, "assign", body={"provider_id": provider})
        row = self.cp(worker, "get", f"{pk}/")
        self.assertEqual((row["flatNumber"], bool(row["raisedByPhone"])), ("101", True))
        self.assertEqual(self.cp(self.resident, "get", f"{pk}/")["providerName"], "Raju Works")
        self.data(self.call(self.admin, "delete", f"/api/v1/service-providers/{provider}/"))
        self.assertEqual(self.cp(self.admin, "get", f"{pk}/")["status"], "pending")


class VisibilityTests(ComplaintTestCase):
    def test_flat_and_common_area(self):
        flat = self.raise_one()["complaintId"]
        common = self.raise_one(flat_id=None, title="Lift")["complaintId"]
        self.assertEqual((self.count(self.resident), self.count(self.neighbour)), (2, 1))
        row = self.cp(self.neighbour, "get", f"{common}/")
        self.assertEqual((row["mine"], "raisedBy" in row), (False, False))
        self.cp(self.neighbour, "get", f"{flat}/", expected=404)
        self.cp(self.neighbour, "delete", f"{common}/", expected=404)
        self.assertEqual(self.count(self.neighbour, "my-complaints/"), 0)
        self.assertEqual(self.count(self.worker), 0)
        self.assertEqual(self.count(self.watch), 0)
        self.raise_one(self.neighbour, 404)
        self.raise_one(self.watch, 404)
        self.raise_one(self.worker, 404, flat_id=None)
        Occupancy.objects.filter(flat=self.flat).update(end_date=timezone.now().date())
        self.cp(self.resident, "get", f"{flat}/", expected=404)

    def test_another_society(self):
        pk = self.raise_one()["complaintId"]
        other = make_user("9100000009")
        make_member(other, Roles.society_admin, self.blue)
        self.assertEqual(self.count(other), 0)
        self.cp(other, "get", f"{pk}/", expected=404)
        self.do(pk, "assign", other, {"admin_id": other.pk}, 404)
        self.raise_one(other, 404, flat_id=None)
        self.raise_one(other, 404, society_id=self.blue.pk)

    def test_staff_reach_nothing_else(self):
        for url in (
            "/api/v1/users/residents/", "/api/v1/users/staff/", "/api/v1/visitors/", "/api/v1/finance/funds/",
            "/api/v1/security/gates/", "/api/v1/gate-operations/deliveries/", "/api/v1/service-providers/invoices/",
        ):
            with self.subTest(url=url):
                self.data(self.call(self.worker, "get", url), 403)
        self.assertEqual(self.data(self.call(self.worker, "get", "/api/v1/service-providers/"))["totalCount"], 0)


class FileTests(ComplaintTestCase):
    def upload(self, pk, user, content=PNG, expected=201):
        response = client_for(access_token_for(user)).post(
            f"{BASE}{pk}/upload-file/", {"file": SimpleUploadedFile("a.png", content)}, format="multipart"
        )
        return self.data(response, expected)

    def test_private_to_those_involved(self):
        common = self.raise_one(flat_id=None)["complaintId"]
        self.upload(common, self.resident, b"nope", 400)
        self.upload(common, self.neighbour, expected=404)
        file_id = self.upload(common, self.resident)["fileId"]
        self.assertEqual(self.cp(self.neighbour, "get", f"{common}/")["files"], [])
        self.cp(self.neighbour, "get", f"{common}/files/{file_id}/", expected=404)
        self.cp(self.worker, "get", f"{common}/files/{file_id}/", expected=404)
        self.do(common, "assign", body={"staff_id": self.staff_id})
        link = self.cp(self.worker, "get", f"{common}/files/{file_id}/")["url"]
        self.assertEqual(b"".join(APIClient().get(link).streaming_content), PNG)
        for _ in range(4):
            self.upload(common, self.resident)
        self.upload(common, self.resident, expected=409)


class AudienceTests(ComplaintTestCase):
    def test_who_hears_live_updates(self):
        def groups(user):
            SessionService.start(user)
            session = UserSession.active_for(user).first()
            return allowed_groups(COMPLAINTS, user.pk, str(session.pk))

        society, flat = self.green.pk, self.flat.pk
        self.assertEqual(
            groups(self.resident), {f"flat.{flat}.complaints", f"society.{society}.complaints-common"}
        )
        self.assertEqual(groups(self.admin), {f"society.{society}.complaints"})
        self.assertEqual(groups(self.worker), set())


class ExistingStaffTests(ComplaintTestCase):
    def test_the_migration_gives_sign_in(self):
        old = Staff.objects.create(
            society=self.green, name="Old Hand", phone="+919800000002", staff_type="housekeeping",
            joined_on=timezone.now().date(),
        )
        import_module("smly_apps.staff.migrations.0002_staff_sign_in").give_sign_in(apps, None)
        old.refresh_from_db()
        self.assertIsNotNone(old.user_id)
        self.assertFalse(old.user.has_usable_password())
        self.assertTrue(Membership.objects.filter(user=old.user, role__code=Roles.staff, is_active=True).exists())
