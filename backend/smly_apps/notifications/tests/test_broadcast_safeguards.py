"""The gaps of the M14 break tests."""
import datetime as dt
import uuid
from unittest.mock import patch

from django.core import mail
from django.test import override_settings
from django.utils import timezone

from smly.constants import Roles
from smly_apps.accounts.models import UserSession
from smly_apps.notifications.email import _pinned
from smly_apps.notifications.models import Broadcast, Device, Notification, NotificationDelivery
from smly_apps.notifications.tasks import sweep
from smly_apps.notifications.tests.test_broadcasts import MessageTestCase
from smly_apps.testsupport.factories import make_member, make_user
from smly_apps.testsupport.messages import MemoryMessageSender

SEND_MAIL = "smly_apps.notifications.views.send_mail"


class BroadcastSafeguardTests(MessageTestCase):
    def guard_alarm(self, expected=201, **changes):
        return self.send(self.watch, "emergency/", expected, **changes)

    def test_a_reused_request_id_for_another_message_is_refused(self):
        key = str(uuid.uuid4())
        self.send(request_id=key)
        self.send(request_id=key, body="Something else", expected=409)
        self.send(path="emergency/", request_id=key, expected=409)
        self.assertEqual(Broadcast.objects.count(), 1)

    def test_a_repeat_emergency_is_confirmed_and_broadcasts_are_capped(self):
        self.guard_alarm()
        self.guard_alarm(409)
        self.guard_alarm(confirm=True)
        Broadcast.objects.update(created_at=timezone.now() - dt.timedelta(minutes=3))
        self.guard_alarm()
        with override_settings(BROADCAST_MAX_PER_DAY=1):
            self.send()
            self.send(expected=429)
            self.send(path="emergency/")

    def test_guards_are_told_of_an_emergency(self):
        self.send(path="emergency/")
        self.assertIn("sent by", Notification.objects.get(user=self.watch).body)

    def test_the_sender_is_named_as_this_society_typed_them(self):
        make_member(self.admin, Roles.society_admin, self.blue)
        type(self.admin).objects.filter(pk=self.admin.pk).update(name="BlueSecretName")
        row = self.send(path="emergency/")
        listed = self.nt(self.admin, "get", "broadcast/")["data"][0]
        told = Notification.objects.get(user=self.watch).body
        for text in (row["sentBy"], listed["sentBy"], told):
            self.assertNotIn("BlueSecretName", text)

    def test_withdrawing_takes_it_back_and_tells_the_same_people(self):
        self.phone_account()
        self.template("emergency_alert")
        row = self.guard_alarm()
        path = f"broadcast/{row['broadcastId']}/withdraw/"
        self.nt(self.resident, "post", path, {"reason": "x"}, 403)
        self.nt(self.watch, "post", path, {}, 400)
        with self.captureOnCommitCallbacks(execute=True):
            done = self.nt(self.watch, "post", path, {"reason": "False alarm"})
        self.assertTrue(done["withdrawnAt"])
        shown = [n["title"] for n in self.nt(self.resident, "get")["data"]]
        self.assertEqual(shown, ["Withdrawn: Water"])
        self.assertEqual(self.received(self.admin), 2)
        self.nt(self.admin, "post", path, {"reason": "again"}, 409)

    def test_a_guard_withdraws_only_their_own_alarm(self):
        for path in ("broadcast/", "emergency/"):
            row = self.send(path=path)
            self.nt(self.watch, "post", f"broadcast/{row['broadcastId']}/withdraw/", {"reason": "x"}, 404)
        other = make_user("9100000009")
        make_member(other, Roles.society_admin, self.blue)
        self.nt(other, "post", f"broadcast/{row['broadcastId']}/withdraw/", {"reason": "x"}, 404)

    def test_queued_messages_of_a_withdrawn_one_are_not_sent(self):
        self.phone_account()
        self.template("emergency_alert")
        with patch("smly_apps.notifications.events.deliver.apply_async", side_effect=OSError):
            row = self.guard_alarm()
        self.nt(self.admin, "post", f"broadcast/{row['broadcastId']}/withdraw/", {"reason": "Wrong"})
        statuses = set(
            NotificationDelivery.objects.filter(notification__broadcast_id=row["broadcastId"])
            .values_list("status", flat=True)
        )
        self.assertEqual(statuses, {"skipped"})

    def test_an_emergency_has_its_own_queue(self):
        self.device(self.resident, "phone-r")
        with patch("smly_apps.notifications.events.deliver.apply_async") as queued:
            self.send()
            self.assertNotIn("queue", queued.call_args.kwargs)
            queued.reset_mock()
            self.send(path="emergency/")
        self.assertEqual({call.kwargs.get("queue") for call in queued.call_args_list}, {"urgent"})

    def test_a_template_needs_a_real_event_and_its_own_placeholders(self):
        self.template("emergancy_alert", expected=400)
        for body in ("{name", "{{name}}", "Pay {amount}"):
            self.template("emergency_alert", body=body, expected=400)
        self.template("bill_issued", body="Pay {amount} by {due}")

    def test_a_key_is_not_taken_as_a_sender(self):
        for channel in ("sms", "whatsapp"):
            self.nt(self.admin, "post", "accounts/", {
                "society_id": self.green.pk, "channel": channel, "sender": "sk_live_SECRETKEY123", "password": "k",
            }, 400)

    def test_an_account_is_tried_and_failures_reach_the_admins(self):
        self.admin.email = "admin@example.com"
        self.admin.save()
        body = {"society_id": self.green.pk, "channel": "email"}
        self.nt(self.admin, "post", "accounts/test/", body, 404)
        with patch("smly_apps.notifications.email.public_host", return_value=True):
            self.account()
            self.nt(self.admin, "post", "accounts/test/", body)
            self.assertEqual(mail.outbox[0].to, ["admin@example.com"])
            self.nt(self.resident, "post", "accounts/test/", body, 403)
            with patch(SEND_MAIL, side_effect=OSError("password=s3cret")):
                answer = self.call(self.admin, "post", "/api/v1/notifications/accounts/test/", body)
            self.assertEqual(answer.status_code, 409)
            self.assertNotIn("s3cret", str(answer.data))
            self.resident.email = "asha@example.com"
            self.resident.save()
            with patch("smly_apps.notifications.tasks.send_mail", side_effect=OSError):
                self.bill()
                for _ in range(5):
                    sweep()
        told = Notification.objects.filter(event="sender_failed")
        self.assertEqual([n.user for n in told], [self.admin])

    def test_an_internal_mail_server_is_refused_on_save(self):
        for host in ("127.0.0.1", "10.0.0.5", "localhost"):
            self.account(400, host=host)

    def test_push_stops_with_the_sign_in_and_devices_are_capped(self):
        self.device(self.resident, "phone-r")
        UserSession.revoke(UserSession.objects.filter(user=self.resident))
        self.assertEqual(Device.objects.count(), 0)
        for number in range(12):
            self.device(self.resident, f"phone-{number}")
        self.assertEqual(Device.objects.filter(user=self.resident).count(), 10)
        self.assertTrue(Device.objects.filter(token="phone-11").exists())

    def test_reading_all_stops_at_what_was_seen(self):
        self.send()
        seen = Notification.objects.get(user=self.resident).pk
        self.send(body="Second")
        self.nt(self.resident, "post", "mark-all-read/", {"up_to": seen})
        self.assertEqual(self.nt(self.resident, "get", "unread-count/"), {"unread": 1})
        self.nt(self.resident, "post", "mark-all-read/", {})
        self.assertEqual(self.nt(self.resident, "get", "unread-count/"), {"unread": 0})

    def test_the_mail_connection_goes_to_the_checked_address(self):
        calls = []

        class Base:
            def _get_socket(self, host, port, timeout):
                calls.append(host)
                if host == "203.0.113.1":
                    raise OSError
                return "socket"

        connection = _pinned(Base, ["203.0.113.1", "203.0.113.2"])()
        self.assertEqual(connection._get_socket("smtp.green.example", 587, 1), "socket")
        self.assertEqual(calls, ["203.0.113.1", "203.0.113.2"])
        self.assertEqual(MemoryMessageSender.sent, [])
