import shutil
import tempfile
from io import BytesIO
from unittest import mock

from asgiref.sync import async_to_sync, sync_to_async
from channels.testing import WebsocketCommunicator
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from PIL import Image

from smly.asgi import application
from smly.constants import Roles
from smly_apps.accounts.models import UserSession
from smly_apps.chat.models import ChatMessage
from smly_apps.chat import views
from smly_apps.chat.views import PER_MINUTE, REPORTS_PER_HOUR
from smly_apps.maintenance.tests.test_maintenance import make_flats
from smly_apps.notifications.models import Device, Notification
from smly_apps.organizations.tests.base import OrganizationTestCase
from smly_apps.payments.tests.test_payments import make_resident
from smly_apps.residents.models import Occupancy
from smly_apps.testsupport.factories import access_token_for, make_member, make_society, make_user
from smly_apps.testsupport.push import MemoryPushSender

BASE = "/api/v1/chat/"


def picture(kind="PNG", **options) -> bytes:
    out = BytesIO()
    Image.new("RGB", (4, 2), "red").save(out, kind, **options)
    return out.getvalue()


PNG = picture()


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
        self.assertEqual(first["sender"], "R (A-101)")
        self.page()
        second = self.send(self.admin, text="Welcome")
        self.assertEqual(second["sender"], "Admin")
        data = self.page()
        self.assertEqual([m["text"] for m in data["messages"]], ["Welcome", "Hello"])
        self.assertEqual(data["unread"], 1)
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
        saved = Image.open(BytesIO(b"".join(self.client.get(link).streaming_content)))
        self.assertEqual((saved.format, saved.size), ("PNG", (4, 2)))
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


class SafeguardTests(ChatTestCase):
    def test_names_are_the_ones_this_society_typed(self):
        self.resident.name = "Elsewhere Name"
        self.resident.save(update_fields=["name"])
        make_member(self.resident, Roles.owner, self.blue)
        row = self.send()
        self.assertEqual(row["sender"], "R (A-101)")
        self.api(self.neighbour, "post", f"messages/{row['messageId']}/report/", {}, 201)
        mine = self.send(self.neighbour)
        self.api(self.resident, "post", f"messages/{mine['messageId']}/report/", {}, 201)
        mute = self.api(self.admin, "post", "mutes/", {"message_id": row["messageId"]}, 201)
        listed = self.api(self.admin, "get", "reports/")["data"] + self.api(self.admin, "get", "mutes/")["data"]
        self.assertNotIn("Elsewhere Name", str([mute, listed]))

    def test_a_photo_keeps_no_hidden_data_and_must_be_readable(self):
        def post(data, expected):
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client_class().post(
                    f"{BASE}messages/", {"society_id": self.green.pk, "photo": SimpleUploadedFile("a.jpg", data)},
                    HTTP_AUTHORIZATION=f"Bearer {access_token_for(self.resident)}",
                )
            return self.data(response, expected)

        exif = Image.Exif()
        exif[0x010F] = "SecretCamera"
        row = post(picture("JPEG", exif=exif), 201)
        link = self.api(self.neighbour, "get", f"messages/{row['messageId']}/photo/")["url"]
        self.assertNotIn(b"SecretCamera", b"".join(self.client.get(link).streaming_content))
        post(b"\xff\xd8\xffbroken", 400)

    def test_a_phone_that_was_away_learns_of_removals(self):
        first, second = self.send()["messageId"], self.send()["messageId"]
        self.api(self.resident, "delete", f"messages/{first}/")
        data = self.page(extra=f"&after_id={second}")
        self.assertEqual((data["messages"], data["removedIds"]), ([], [first]))

    def test_the_admin_hears_of_a_report_once(self):
        row = self.send()
        url = f"messages/{row['messageId']}/report/"
        make_member(other := make_user("9400000007"), Roles.society_admin, self.green)
        self.api(self.neighbour, "post", url, {}, 201)
        self.api(other, "post", url, {}, 201)
        told = Notification.objects.filter(title="A chat message was reported")
        self.assertEqual(sorted(told.values_list("user_id", flat=True)), sorted([self.admin.pk, other.pk]))
        self.assertNotIn("Hello", str(list(told.values_list("body", flat=True))))

    def test_reports_have_an_hourly_limit(self):
        with mock.patch.object(views, "PER_MINUTE", 100):
            ids = [self.send()["messageId"] for _ in range(REPORTS_PER_HOUR + 1)]
        for message_id in ids[:-1]:
            self.api(self.neighbour, "post", f"messages/{message_id}/report/", {}, 201)
        self.api(self.neighbour, "post", f"messages/{ids[-1]}/report/", {}, 429)

    def test_a_retry_with_the_same_key_sends_once(self):
        def post(text, expected, key="abc"):
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client_class().post(
                    f"{BASE}messages/", {"society_id": self.green.pk, "text": text},
                    content_type="application/json", HTTP_IDEMPOTENCY_KEY=key,
                    HTTP_AUTHORIZATION=f"Bearer {access_token_for(self.resident)}",
                )
            return self.data(response, expected)

        self.assertEqual(post("Hi", 201)["messageId"], post("Hi", 201)["messageId"])
        post("Other", 409)
        post("Hi", 400, key="k" * 81)
        self.assertEqual(ChatMessage.objects.count(), 1)

    def test_a_new_member_starts_with_nothing_unread(self):
        self.send()
        self.assertEqual(self.page()["unread"], 0)
        self.send()
        self.assertEqual(self.page()["unread"], 1)

    def test_the_admin_can_moderate_a_room_that_is_off(self):
        row = self.send()
        mute_of = self.send(self.neighbour)
        self.green.settings = {"common_chat": False}
        self.green.save(update_fields=["settings"])
        self.assertEqual(len(self.page(self.admin)["messages"]), 2)
        self.api(self.resident, "delete", f"messages/{row['messageId']}/", expected=404)
        self.api(self.admin, "delete", f"messages/{row['messageId']}/")
        mute = self.api(self.admin, "post", "mutes/", {"message_id": mute_of["messageId"]}, 201)
        self.api(self.admin, "delete", f"mutes/{mute['muteId']}/")
        self.send(self.admin, expected=409)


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
