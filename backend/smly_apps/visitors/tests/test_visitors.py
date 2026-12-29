import datetime as dt
import shutil
import tempfile
import threading

from asgiref.sync import async_to_sync, sync_to_async
from channels.testing import WebsocketCommunicator
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from smly.asgi import application
from smly.constants import Roles
from smly_apps.accounts.models import UserSession
from smly_apps.audit.models import AuditLog
from smly_apps.maintenance.tests.test_maintenance import make_flats
from smly_apps.notifications.events import publish
from smly_apps.notifications.models import Device
from smly_apps.organizations.tests.base import OrganizationTestCase
from smly_apps.payments.tests.test_payments import make_resident
from smly_apps.residents.models import Occupancy
from smly_apps.security.models import Gate
from smly_apps.testsupport.factories import access_token_for, make_member, make_society, make_user
from smly_apps.testsupport.push import MemoryPushSender
from smly_apps.units.models import Flat
from smly_apps.visitors.models import Visit, VisitInvitation

BASE = "/api/v1/visitors/"
DEVICES = "/api/v1/notifications/devices/"
PNG = b"\x89PNG\r\n\x1a\nface"


def client_for(token: str) -> APIClient:
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


class VisitorTestCase(OrganizationTestCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        override = override_settings(PRIVATE_MEDIA_ROOT=folder)
        override.enable()
        self.addCleanup(override.disable)
        MemoryPushSender.sent, MemoryPushSender.result = [], "sent"
        self.flat, self.second = make_flats(self.green, ["101", "102"])
        self.resident = make_resident(self.green, self.flat, "9400000001")
        self.neighbour = make_resident(self.green, self.second, "9400000002", "tenant")
        self.watch = make_user("9600000001", name="Ravi")
        make_member(self.watch, Roles.guard, self.green)

    def api(self, user, method, path, body=None, expected=200):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.call(user, method, BASE + path, body)
        return self.data(response, expected)

    def visit(self, expected=201, user=None, **changes):
        body = {"flat_id": self.flat.pk, "name": "Courier Kumar", "purpose": "Delivery", **changes}
        return self.api(user or self.watch, "post", "", body, expected)

    def act(self, visit, action, user=None, expected=200):
        return self.api(user or self.watch, "post", f"{visit['visitId']}/{action}/", {}, expected)

    def invite(self, expected=201, user=None, days=1, **changes):
        body = {
            "flat_id": self.flat.pk, "name": "Asha",
            "valid_until": (timezone.now() + dt.timedelta(days=days)).isoformat(), **changes,
        }
        return self.api(user or self.resident, "post", "pre-approvals/", body, expected)

    def verify(self, code, expected=200, user=None):
        body = {"society_id": self.green.pk, "code": code}
        return self.api(user or self.watch, "post", "verify-code/", body, expected)

    def upload(self, path, content=PNG, user=None, expected=201):
        with self.captureOnCommitCallbacks(execute=True):
            response = client_for(access_token_for(user or self.watch)).post(
                BASE + path, {"file": SimpleUploadedFile("x.png", content)}, format="multipart"
            )
        return self.data(response, expected)

    def device(self, user, token):
        client = client_for(access_token_for(user))
        self.data(client.post(DEVICES, {"token": token, "platform": "android"}, format="json"))


class ApprovalTests(VisitorTestCase):
    def test_entry_needs_a_residents_yes(self):
        visit = self.visit()
        self.assertEqual((visit["status"], visit["registeredBy"]), ("pending", "Ravi"))
        self.act(visit, "check-in", expected=409)
        for user in (self.watch, self.admin, self.rwp):
            self.act(visit, "approve", user, 403)
        self.act(visit, "approve", self.neighbour, 404)
        answered = self.act(visit, "approve", self.resident)
        self.assertEqual(answered["status"], "approved")
        self.assertNotIn("decidedBy", answered)
        self.act(visit, "reject", self.resident, 409)
        self.assertEqual(self.act(visit, "check-in")["status"], "checked_in")
        self.assertEqual(self.api(self.watch, "get", "active/")["totalCount"], 1)
        self.act(visit, "check-in", expected=409)
        self.assertEqual(self.act(visit, "check-out")["status"], "checked_out")
        events = self.api(self.resident, "get", f"{visit['visitId']}/history/")["events"]
        self.assertEqual([e["action"] for e in events],
                         ["visit_registered", "visit_approved", "visit_checked_in", "visit_checked_out"])
        self.assertNotIn("by", events[0])

    def test_family_needs_the_flag(self):
        visit = self.visit()
        sponsor = Occupancy.objects.get(flat=self.flat)
        daughter = make_resident(self.green, self.second, "9400000003")
        Occupancy.objects.filter(resident__user=daughter).update(
            flat=self.flat, relation="family", sponsor=sponsor
        )
        self.assertEqual(self.api(daughter, "get", "my-visitors/")["totalCount"], 1)
        self.act(visit, "approve", daughter, 403)
        Occupancy.objects.filter(resident__user=daughter).update(can_approve_visitors=True)
        self.act(visit, "approve", daughter)

    def test_a_landlord_elsewhere_sees_nothing_and_cannot_answer(self):
        self.visit()
        Occupancy.objects.filter(flat=self.flat).update(lives_here=False)
        self.api(self.resident, "get", "my-visitors/", expected=403)
        self.visit(expected=409)

    def test_only_from_move_in_and_not_after_leaving(self):
        visit = self.visit()
        Visit.objects.update(created_at=timezone.now() - dt.timedelta(days=30))
        Occupancy.objects.filter(flat=self.flat).update(start_date=timezone.now().date() - dt.timedelta(days=2))
        self.assertEqual(self.api(self.resident, "get", "my-visitors/")["totalCount"], 0)
        self.act(visit, "approve", self.resident, 404)
        Occupancy.objects.filter(flat=self.flat).update(end_date=timezone.now().date())
        self.api(self.resident, "get", "my-visitors/", expected=403)

    def test_details_are_fixed_once_answered(self):
        visit = self.visit()
        url = f"{visit['visitId']}/"
        self.assertEqual(self.api(self.watch, "patch", url, {"name": "Kumar S"})["name"], "Kumar S")
        self.act(visit, "approve", self.resident)
        self.api(self.watch, "patch", url, {"name": "Someone Else"}, 409)
        self.api(self.watch, "patch", url, {"people": 5}, 409)
        self.assertEqual(self.api(self.watch, "patch", url, {"cancelled": True})["status"], "cancelled")
        self.api(self.watch, "patch", url, {"cancelled": True}, 409)
        self.act(visit, "check-in", expected=409)

    def test_who_may_see_and_register(self):
        visit = self.visit()
        for user in (self.owner, self.nobody):
            for path in ("", "active/", "my-visitors/", "pending-approvals/", "pre-approvals/", "statistics/"):
                self.api(user, "get", path, expected=403)
            self.visit(user=user, expected=403)
        self.visit(user=self.admin, expected=403)
        self.visit(user=self.resident, expected=403)
        self.assertEqual(self.api(self.neighbour, "get", "")["totalCount"], 0)
        self.api(self.neighbour, "get", f"{visit['visitId']}/", expected=404)
        self.assertEqual(self.api(self.resident, "get", "pending-approvals/")["totalCount"], 1)
        self.api(self.watch, "get", "statistics/", expected=403)
        found = self.api(self.admin, "get", "?search_key=101&filter_key=status&filter_value=pending")
        self.assertEqual(found["totalCount"], 1)
        stats = self.api(self.admin, "get", "statistics/")["societies"][0]
        self.assertEqual((stats["total"], stats["byStatus"]), (1, {"pending": 1}))

    def test_another_societys_things_are_not_there(self):
        visit = self.visit()
        other = make_user("9100000009")
        make_member(other, Roles.guard, self.blue)
        self.api(other, "get", f"{visit['visitId']}/", expected=404)
        self.act(visit, "check-in", other, 404)
        self.visit(user=other, expected=404)
        self.assertEqual(self.api(other, "get", "")["totalCount"], 0)
        gate = Gate.objects.create(society=self.blue, name="B")
        self.visit(gate_id=gate.pk, expected=404)
        self.verify(self.invite()["code"], 404, other)
        Flat.objects.filter(pk=self.flat.pk).update(is_active=False)
        self.visit(expected=404)


class InvitationTests(VisitorTestCase):
    def test_a_single_pass_admits_once(self):
        made = self.invite()
        code = made["code"]
        self.assertRegex(code, r"^[0-9]{8}$")
        self.assertNotIn(code, VisitInvitation.objects.get().code_hash)
        self.assertNotIn(code, str(list(AuditLog.objects.values_list("new_values", flat=True))))
        self.assertNotIn("code", self.api(self.resident, "get", f"pre-approvals/{made['invitationId']}/"))
        self.assertEqual(self.verify(code)["flatId"], self.flat.pk)
        self.visit(code=code, flat_id=self.second.pk, expected=400)
        visit = self.visit(code=code, name="")
        self.assertEqual((visit["status"], visit["name"]), ("approved", "Asha"))
        self.act(visit, "check-in")
        self.visit(code=code, expected=400)
        self.verify(code, 400)

    def test_a_repeating_pass_until_revoked(self):
        made = self.invite(single_use=False, days=30)
        for _ in range(2):
            self.assertEqual(self.visit(code=made["code"])["status"], "approved")
        url = f"pre-approvals/{made['invitationId']}/revoke/"
        self.api(self.neighbour, "post", url, {}, 404)
        self.api(self.resident, "post", url, {})
        self.verify(made["code"], 400)

    def test_dead_codes_and_bad_dates(self):
        made = self.invite()
        VisitInvitation.objects.update(
            valid_from=timezone.now() - dt.timedelta(days=2), valid_until=timezone.now() - dt.timedelta(days=1)
        )
        self.verify(made["code"], 400)
        fresh = self.invite()
        Occupancy.objects.filter(flat=self.flat).update(end_date=timezone.now().date())
        self.verify(fresh["code"], 400)
        self.invite(expected=403)
        Occupancy.objects.filter(flat=self.flat).update(end_date=None)
        self.invite(days=-1, expected=400)
        self.invite(days=400, expected=400)
        self.invite(flat_id=self.second.pk, expected=404)

    def test_guessing_is_slowed(self):
        cache.clear()
        statuses = [
            self.call(self.watch, "post", f"{BASE}verify-code/",
                      {"society_id": self.green.pk, "code": f"{n:08d}"}).status_code
            for n in range(25)
        ]
        self.assertIn(429, statuses)
        self.visit()


class FileTests(VisitorTestCase):
    def test_photo_is_seen_by_gate_and_flat(self):
        visit = self.visit()
        url = f"{visit['visitId']}/upload-photo/"
        self.upload(url, b"%PDF-1.4", expected=400)
        self.upload(url, PNG + b"0" * (5 * 1024 * 1024), expected=400)
        self.upload(url, user=self.resident, expected=403)
        self.upload(url)
        self.upload(url, expected=409)
        link = self.api(self.resident, "get", f"{visit['visitId']}/photo/")["url"]
        self.api(self.neighbour, "get", f"{visit['visitId']}/photo/", expected=404)
        response = APIClient().get(link)
        self.assertEqual(b"".join(response.streaming_content), PNG)
        Occupancy.objects.filter(flat=self.flat).update(end_date=timezone.now().date())
        self.assertEqual(APIClient().get(link).status_code, 404)

    def test_identity_documents_are_for_managers_and_logged(self):
        visit = self.visit()
        url = f"{visit['visitId']}/upload-document/"
        saved = self.upload(url, b"%PDF-1.4 id")
        self.upload(url)
        self.upload(url)
        self.upload(url, expected=409)
        path = f"{visit['visitId']}/documents/{saved['documentId']}/"
        for user in (self.watch, self.resident):
            self.api(user, "get", path, expected=403)
            self.assertNotIn("documents", self.api(user, "get", f"{visit['visitId']}/"))
        self.assertEqual(len(self.api(self.admin, "get", f"{visit['visitId']}/")["documents"]), 3)
        link = self.api(self.admin, "get", path)["url"]
        self.assertFalse(AuditLog.objects.filter(action="visit_document_opened").exists())
        self.assertEqual(APIClient().get(link).status_code, 200)
        self.assertEqual(AuditLog.objects.get(action="visit_document_opened").actor, self.admin)


class PushTests(VisitorTestCase):
    def test_who_is_told(self):
        self.device(self.resident, "phone-r")
        self.device(self.neighbour, "phone-n")
        self.device(self.watch, "phone-g")
        visit = self.visit()
        self.assertEqual([m["token"] for m in MemoryPushSender.sent], ["phone-r"])
        self.assertEqual(MemoryPushSender.sent[0]["data"]["visitId"], str(visit["visitId"]))
        self.act(visit, "approve", self.resident)
        self.assertEqual(MemoryPushSender.sent[-1]["token"], "phone-g")

    def test_signing_out_stops_push_and_dead_tokens_go(self):
        self.device(self.resident, "phone-r")
        UserSession.revoke(UserSession.objects.filter(user=self.resident))
        self.visit()
        self.assertEqual(MemoryPushSender.sent, [])
        self.device(self.resident, "phone-r")
        MemoryPushSender.result = "gone"
        self.visit()
        self.assertFalse(Device.objects.exists())

    def test_a_phone_belongs_to_its_last_sign_in(self):
        self.device(self.resident, "shared")
        self.device(self.neighbour, "shared")
        self.assertEqual(Device.objects.get().user, self.neighbour)
        client = client_for(access_token_for(self.resident))
        self.data(client.delete(DEVICES, {"token": "shared"}, format="json"))
        self.assertEqual(Device.objects.count(), 1)

    @override_settings(PUSH_SENDER="smly_apps.testsupport.push.Missing")
    def test_a_broken_sender_never_fails_the_request(self):
        with self.assertLogs("smly_apps.notifications.events"):
            self.visit()


class HandoverTests(VisitorTestCase):
    def test_pending_visitors_are_passed_on(self):
        self.visit()
        board = self.data(self.call(self.watch, "get", "/api/v1/security/dashboard/"))
        self.assertEqual(board["societies"][0]["pendingVisitors"], 1)


class ConcurrencyAndSocketTests(TransactionTestCase):
    serialized_rollback = True

    def setUp(self):
        cache.clear()
        self.society = make_society("RWP", "VISIT")
        flat = make_flats(self.society, ["1"])[0]
        self.flat = flat
        self.resident = make_resident(self.society, flat, "9500000001")
        self.watch = make_user("9500000002")
        make_member(self.watch, Roles.guard, self.society)
        self.resident_token = access_token_for(self.resident)
        self.watch_token = access_token_for(self.watch)

    def register(self):
        body = {"flat_id": self.flat.pk, "name": "V"}
        return client_for(self.watch_token).post(BASE, body, format="json").json()["data"]["visitId"]

    def test_two_answers_at_once_give_one(self):
        visit_id = self.register()
        results, barrier = [], threading.Barrier(2)

        def answer(action):
            client = client_for(self.resident_token)
            barrier.wait()
            try:
                results.append(client.post(f"{BASE}{visit_id}/{action}/", {}, format="json").status_code)
            finally:
                connection.close()

        threads = [threading.Thread(target=answer, args=(a,)) for a in ("approve", "reject")]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(results), [200, 409])

    async def connect(self, path, token):
        socket = WebsocketCommunicator(application, path)
        connected, _ = await socket.connect()
        self.assertTrue(connected)
        await socket.send_json_to({"token": token})
        return socket

    async def closed_with(self, socket):
        message = await socket.receive_output(timeout=3)
        self.assertEqual(message["type"], "websocket.close")
        return message["code"]

    def test_events_reach_only_those_who_may_see_them(self):
        async def scenario():
            flat_socket = await self.connect("/ws/visitor-approvals/", self.resident_token)
            gate_socket = await self.connect("/ws/visitors/", self.watch_token)
            for socket in (flat_socket, gate_socket):
                self.assertEqual((await socket.receive_json_from(timeout=3))["type"], "ready")
            visit_id = await sync_to_async(self.register)()
            for socket in (flat_socket, gate_socket):
                got = await socket.receive_json_from(timeout=3)
                self.assertEqual((got["event"], got["data"]["visitId"]), ("visit_registered", visit_id))
            # The resident moves out while the socket is open.
            await sync_to_async(Occupancy.objects.update)(end_date=timezone.now().date())
            await sync_to_async(client_for(self.watch_token).patch)(
                f"{BASE}{visit_id}/", {"cancelled": True}, format="json"
            )
            self.assertEqual((await gate_socket.receive_json_from(timeout=3))["event"], "visit_cancelled")
            self.assertTrue(await flat_socket.receive_nothing(timeout=0.5))
            # And the guard signs out.
            await sync_to_async(UserSession.revoke)(UserSession.objects.filter(user=self.watch))
            await sync_to_async(publish)("visit_updated", {}, [f"society.{self.society.pk}.visitors"])
            self.assertEqual(await self.closed_with(gate_socket), 4401)
            await flat_socket.disconnect()

        async_to_sync(scenario)()

    def test_who_may_open_a_socket(self):
        async def scenario():
            bad = await self.connect("/ws/visitors/", "not-a-token")
            self.assertEqual(await self.closed_with(bad), 4401)
            for token in (self.resident_token, self.watch_token):
                socket = await self.connect("/ws/guard-activity/", token)
                self.assertEqual(await self.closed_with(socket), 4403)

        async_to_sync(scenario)()
