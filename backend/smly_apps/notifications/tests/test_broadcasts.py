import uuid

from django.core import mail
from django.test import override_settings

from smly.constants import Roles
from smly_apps.notifications.models import ChannelAccount, Notification, NotificationDelivery
from smly_apps.notifications.otp import AccountOtpSender
from smly_apps.notifications.tests.test_inbox import BASE, InboxTestCase
from smly_apps.testsupport.factories import make_member, make_user
from smly_apps.testsupport.messages import MemoryMessageSender
from smly_apps.units.models import Wing

KEY = "mVn6p3yqk3c2gQ0mY0kqS1r8c1uE1m5z0m2w3x4y5zA="
FAKE = "smly_apps.testsupport.messages.MemoryMessageSender"


@override_settings(PAYMENT_ENCRYPTION_KEYS=[KEY], SMS_SENDER=FAKE, WHATSAPP_SENDER=FAKE)
class MessageTestCase(InboxTestCase):
    def setUp(self):
        super().setUp()
        MemoryMessageSender.sent = []

    def send(self, user=None, path="broadcast/", expected=201, **changes):
        body = {"society_id": self.green.pk, "title": "Water", "body": "No water at 5",
                "request_id": str(uuid.uuid4()), **changes}
        with self.captureOnCommitCallbacks(execute=True):
            return self.nt(user or self.admin, "post", path, body, expected)

    def phone_account(self, channel="sms", sender="GREENS", **changes):
        body = {"society_id": self.green.pk, "channel": channel, "sender": sender, "password": "key", **changes}
        return self.nt(self.admin, "post", "accounts/", body)

    def template(self, event, channel="sms", body="{society}: {message}", expected=201, **changes):
        data = {"society_id": self.green.pk, "event": event, "channel": channel, "body": body,
                "provider_template_id": "T1", **changes}
        return self.nt(self.admin, "post", "templates/", data, expected)

    def received(self, user) -> int:
        return Notification.objects.filter(user=user).count()


class BroadcastTests(MessageTestCase):
    def test_each_resident_of_the_audience_once(self):
        row = self.send()
        self.assertEqual((row["recipients"], row["audience"]), (2, "society"))
        self.send(audience="flats", flat_ids=[self.second.pk])
        self.assertEqual((self.received(self.resident), self.received(self.neighbour)), (1, 2))
        wing = Wing.objects.create(society=self.green, building=self.flat.building, name="A-wing")
        type(self.flat).objects.filter(pk=self.flat.pk).update(wing=wing)
        self.assertEqual(self.send(audience="wing", wing_id=wing.pk)["recipients"], 1)
        self.assertEqual(self.nt(self.admin, "get", "broadcast/")["totalCount"], 3)

    def test_a_repeated_request_sends_once(self):
        key = str(uuid.uuid4())
        first = self.send(request_id=key)
        again = self.send(request_id=key, expected=200)
        self.assertEqual(again["broadcastId"], first["broadcastId"])
        self.assertEqual(Notification.objects.count(), 2)

    def test_who_may_send_and_where(self):
        for user in (self.resident, self.watch):
            self.send(user, expected=403)
        self.send(self.resident, "emergency/", 403)
        other = make_user("9100000009")
        make_member(other, Roles.society_admin, self.blue)
        self.send(other, expected=404)
        self.send(other, "emergency/", 404)
        self.send(audience="flats", flat_ids=[999999], expected=404)
        self.send(audience="wing", expected=400)

    def test_an_emergency_from_a_guard_reaches_all_and_names_the_sender(self):
        self.nt(self.resident, "patch", "preferences/", {"category": "society", "channel": "push", "enabled": False})
        self.nt(self.resident, "patch", "preferences/", {"category": "emergency", "channel": "push", "enabled": False}, 400)
        self.phone_account()
        self.template("emergency_alert")
        self.device(self.resident, "phone-r")
        row = self.send(self.watch, "emergency/")
        self.assertTrue(row["urgent"])
        self.assertIn("Ravi", Notification.objects.get(user=self.admin).body)
        self.assertNotIn("Ravi", Notification.objects.get(user=self.resident).body)
        self.assertEqual(self.received(self.watch), 0)
        # The admin, the other guard and both residents; not the guard who raised it.
        self.assertEqual(len(MemoryMessageSender.sent), 4)
        channels = set(
            NotificationDelivery.objects.filter(notification__user=self.resident).values_list("channel", flat=True)
        )
        self.assertEqual(channels, {"push", "email", "sms"})


class PhoneChannelTests(MessageTestCase):
    def reasons(self) -> list:
        return list(NotificationDelivery.objects.filter(channel="sms").values_list("status", "reason"))

    def opt_in(self):
        self.nt(self.resident, "patch", "preferences/", {"category": "billing", "channel": "sms", "enabled": True})

    def test_sms_only_where_opted_in_for_that_category(self):
        self.bill()
        self.assertEqual(self.reasons(), [])
        self.opt_in()
        self.send(audience="flats", flat_ids=[self.flat.pk])
        self.assertEqual(self.reasons(), [])

    def test_sms_is_the_approved_text(self):
        self.opt_in()
        self.template("bill_issued", body="Bill {number}, flat {flat}: {amount} by {due}")
        self.phone_account()
        self.bill()
        NotificationDelivery.objects.filter(channel="sms").update(status="queued")
        from smly_apps.notifications.tasks import sweep

        sweep()
        sent = MemoryMessageSender.sent[-1]
        self.assertEqual((sent["account"], sent["template"]), ("GREENS", "T1"))
        self.assertIn("flat 101: 500.00", sent["text"])

    def test_no_template_means_no_sms(self):
        self.opt_in()
        self.phone_account()
        self.bill()
        self.assertEqual(self.reasons(), [("skipped", "No approved template")])

    def test_templates_are_checked_and_private(self):
        self.template("bill_issued", body="{user.password}", expected=400)
        self.template("bill_issued", provider_template_id="", expected=400)
        pk = self.template("bill_issued")["templateId"]
        self.template("bill_issued", expected=400)
        self.assertFalse(self.nt(self.admin, "delete", f"templates/{pk}/")["isActive"])
        other = make_user("9100000009")
        make_member(other, Roles.society_admin, self.blue)
        self.nt(other, "patch", f"templates/{pk}/", {"body": "x"}, 404)
        self.nt(self.resident, "get", f"templates/?society_id={self.green.pk}", expected=403)


class OtpTests(MessageTestCase):
    def platform(self, expected=200, user=None, **changes):
        body = {"channel": "sms", "sender": "SMLYIO", "password": "key", "otp_template_id": "OTP1", **changes}
        return self.nt(user or self.rwp, "post", "platform-accounts/", body, expected)

    def test_codes_go_through_rwps_account_only(self):
        self.platform(403, self.admin)
        self.platform()
        sender = AccountOtpSender()
        sender.send("+919400000001", "Your SMLY code is 123456")
        self.phone_account()
        sender.send("+919400000001", "Your SMLY code is 123456")
        sender.send("+919999999999", "Your SMLY code is 123456")
        self.assertEqual([m["account"] for m in MemoryMessageSender.sent], ["SMLYIO", "SMLYIO", "SMLYIO"])
        self.assertEqual(Notification.objects.count(), 0)

    def test_email_codes_and_no_leak_on_failure(self):
        sender = AccountOtpSender()
        with self.assertLogs("smly_apps.notifications.otp") as logs:
            sender.send("+919400000001", "Your SMLY code is 123456")
        self.assertNotIn("123456", "".join(logs.output))
        self.assertEqual((ChannelAccount.objects.count(), len(mail.outbox)), (0, 0))
