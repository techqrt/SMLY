import shutil
import tempfile

from asgiref.sync import async_to_sync, sync_to_async
from channels.testing import WebsocketCommunicator
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from smly.asgi import application
from smly.constants import Roles
from smly_apps.accounts.models import UserSession
from smly_apps.chat.models import ChatMessage
from smly_apps.chat.views import PER_MINUTE
from smly_apps.maintenance.tests.test_maintenance import make_flats
from smly_apps.notifications.models import Device, Notification
from smly_apps.organizations.tests.base import OrganizationTestCase
from smly_apps.payments.tests.test_payments import make_resident
from smly_apps.residents.models import Occupancy
from smly_apps.testsupport.factories import access_token_for, make_member, make_society, make_user
from smly_apps.testsupport.push import MemoryPushSender

BASE = "/api/v1/chat/"
PNG = b"\x89PNG\r\n\x1a\nface"


class ChatTestCase(OrganizationTestCase):
    def setUp(self):
        super().setUp()
        folder = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, folder)
        override = override_settings(PRIVATE_MEDIA_ROOT=folder)
        override.enable()
        self.addCleanup(override.disable)
        MemoryPushSender.sent, MemoryPushSender.result = [], "sent"
        flat, second = make_flats(self.green, ["101", "102"])
        self.resident = make_resident(self.green, flat, "9400000001")
        self.neighbour = make_resident(self.green, second, "9400000002", "tenant")

    def api(self, user, method, path, body=None, expected=200):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.call(user, method, BASE + path, body)
        return self.data(response, expected)

    def send(self, user=None, expected=201, **body):
        body = {"society_id": self.green.pk, "text": "Hello", **body}
        return self.api(user or self.resident, "post", "messages/", body, expected)

    def page(self, user=None, expected=200, extra=""):
        return self.api(user or self.neighbour, "get", f"messages/?society_id={self.green.pk}{extra}",
                        expected=expected)

    def phone(self, user, token: str):
        access_token_for(user)
        session = UserSession.objects.filter(user=user).latest("pk")
        Device.objects.create(user=user, session=session, token=token, platform="android")

    def pushed(self) -> set:
        return {sent["token"] for sent in MemoryPushSender.sent}


class MessageTests(ChatTestCase):
    def test_residents_and_the_admin_share_one_room(self):
        first = self.send()
        self.assertEqual(first["sender"], "Resident (A-101)")
        second = self.send(self.admin, text="Welcome")
        self.assertEqual(second["sender"], "Admin")
        data = self.page()
        self.assertEqual([m["text"] for m in data["messages"]], ["Welcome", "Hello"])
        self.assertEqual(data["unread"], 2)
        self.assertNotIn("9400000001", str(data))
        self.api(self.neighbour, "post", "read/", {"society_id": self.green.pk, "message_id": second["messageId"]})
        self.assertEqual(self.page()["unread"], 0)

    def test_older_and_newer_pages(self):
        ids = [self.send(text=str(n))["messageId"] for n in range(3)]
        data = self.page(extra="&limit=2")
        self.assertEqual(([m["text"] for m in data["messages"]], data["hasMore"]), (["2", "1"], True))
        older = self.page(extra=f"&before_id={ids[1]}")
        self.assertEqual([m["text"] for m in older["messages"]], ["0"])
        newer = self.page(extra=f"&after_id={ids[0]}")
        self.assertEqual([m["text"] for m in newer["messages"]], ["1", "2"])

    def test_who_is_kept_out(self):
        self.send(self.guard, expected=404)
        self.page(self.guard, expected=404)
        outsider = make_user("9700000001")
        make_member(outsider, Roles.society_admin, self.blue)
        self.send(outsider, expected=404)
        row = self.send()
        self.api(outsider, "delete", f"messages/{row['messageId']}/", expected=404)
        Occupancy.objects.filter(resident__user=self.neighbour).update(end_date=timezone.localdate())
        self.page(expected=404)

    def test_switched_off_refuses_and_keeps_history(self):
        self.send()
        self.green.settings = {"common_chat": False}
        self.green.save(update_fields=["settings"])
        self.send(expected=409)
        self.page(expected=409)
        self.assertEqual(ChatMessage.objects.count(), 1)

    def test_empty_and_too_many(self):
        self.send(text="  ", expected=400)
        for _ in range(PER_MINUTE):
            self.send()
        self.send(expected=429)
        self.send(self.neighbour)

    def test_a_photo_opens_through_a_link_until_removed(self):
        def post(data):
            with self.captureOnCommitCallbacks(execute=True):
                return self.client_class().post(
                    f"{BASE}messages/", data, HTTP_AUTHORIZATION=f"Bearer {access_token_for(self.resident)}"
                )

        bad = post({"society_id": self.green.pk, "photo": SimpleUploadedFile("a.pdf", b"%PDF-1.4")})
        self.assertEqual(bad.status_code, 400)
        response = post({"society_id": self.green.pk, "photo": SimpleUploadedFile("a.png", PNG)})
        row = self.data(response, 201)
        self.assertTrue(row["hasPhoto"])
        path = f"messages/{row['messageId']}/photo/"
        link = self.api(self.neighbour, "get", path)["url"]
        self.assertEqual(b"".join(self.client.get(link).streaming_content), PNG)
        self.api(self.resident, "delete", f"messages/{row['messageId']}/")
        self.assertEqual(self.client.get(link).status_code, 404)
        self.api(self.neighbour, "get", path, expected=404)


class ModerationTests(ChatTestCase):
    def test_removing(self):
        row = self.send(text="Rude")
        url = f"messages/{row['messageId']}/"
        self.api(self.neighbour, "delete", url, expected=403)
        self.api(self.admin, "delete", url)
        self.api(self.admin, "delete", url, expected=409)
        seen = self.page()["messages"][0]
        self.assertEqual((seen["text"], seen["removed"]), ("", True))
        self.assertEqual(self.page(self.admin)["messages"][0]["text"], "Rude")

    def test_reporting_reaches_the_admin(self):
        row = self.send()
        url = f"messages/{row['messageId']}/report/"
        self.api(self.resident, "post", url, {}, 400)
        self.api(self.neighbour, "post", url, {"reason": "Abuse"}, 201)
        self.api(self.neighbour, "post", url, {}, 409)
        found = self.api(self.admin, "get", "reports/")["data"]
        self.assertEqual([(r["reason"], r["text"]) for r in found], [("Abuse", "Hello")])
        self.api(self.neighbour, "get", "reports/", expected=403)

    def test_muting_and_unmuting(self):
        row = self.send()
        body = {"message_id": row["messageId"]}
        self.api(self.neighbour, "post", "mutes/", body, 403)
        mute = self.api(self.admin, "post", "mutes/", body, 201)
        self.send(expected=403)
        self.assertTrue(self.page(self.resident)["muted"])
        self.assertEqual(len(self.api(self.admin, "get", "mutes/")["data"]), 1)
        self.api(self.admin, "delete", f"mutes/{mute['muteId']}/")
        self.send()
        own = self.send(self.admin)
        self.api(self.admin, "post", "mutes/", {"message_id": own["messageId"]}, 400)


class PushTests(ChatTestCase):
    def setUp(self):
        super().setUp()
        for user, token in ((self.resident, "sender"), (self.neighbour, "other"), (self.admin, "admin"),
                            (self.guard, "gate")):
            self.phone(user, token)

    def test_every_message_is_pushed_without_an_inbox_entry(self):
        self.send()
        self.send()
        self.assertEqual(self.pushed(), {"other", "admin"})
        self.assertEqual(len(MemoryPushSender.sent), 4)
        self.assertEqual(Notification.objects.count(), 0)

    def test_a_person_turns_their_pushes_off(self):
        self.api(self.neighbour, "put", "notifications/", {"society_id": self.green.pk, "enabled": False})
        self.send()
        self.assertEqual(self.pushed(), {"admin"})
        self.assertFalse(self.page()["pushEnabled"])


class SocketTests(TransactionTestCase):
    serialized_rollback = True

    def setUp(self):
        cache.clear()

    def test_only_the_society_hears_it(self):
        green, blue = make_society("RWP", "GREEN"), make_society("RWP", "BLUE")
        first, second = make_flats(green, ["101", "102"])
        (elsewhere,) = make_flats(blue, ["1"])
        writer = make_resident(green, first, "9400000001")
        reader = make_resident(green, second, "9400000002")
        stranger = make_resident(blue, elsewhere, "9400000003")
        tokens = [access_token_for(user) for user in (reader, stranger)]

        def post():
            client = OrganizationTestCase.call(
                self, writer, "post", f"{BASE}messages/", {"society_id": green.pk, "text": "Hi"}
            )
            assert client.status_code == 201, client.content

        async def run():
            sockets = []
            for token in tokens:
                socket = WebsocketCommunicator(application, "/ws/chat/")
                await socket.connect()
                await socket.send_json_to({"token": token})
                self.assertEqual(await socket.receive_json_from(), {"type": "ready"})
                sockets.append(socket)
            await sync_to_async(post)()
            event = await sockets[0].receive_json_from()
            self.assertEqual(event["event"], "chat_message")
            self.assertTrue(await sockets[1].receive_nothing())
            for socket in sockets:
                await socket.disconnect()

        async_to_sync(run)()
