import datetime as dt
import uuid
from unittest.mock import patch

from django.core import mail
from django.test import override_settings
from django.utils import timezone

from smly.constants import Roles
from smly_apps.maintenance.tasks import send_due_reminders
from smly_apps.maintenance.tests.test_maintenance import make_flats
from smly_apps.notifications.consumers import NOTIFICATIONS, allowed_groups
from smly_apps.notifications.email import public_host
from smly_apps.notifications.models import ChannelAccount, Notification, NotificationDelivery
from smly_apps.notifications.tasks import sweep
from smly_apps.organizations.dates import today
from smly_apps.testsupport.factories import make_member, make_user
from smly_apps.testsupport.push import MemoryPushSender
from smly_apps.visitors.tests.test_visitors import VisitorTestCase

BASE = "/api/v1/notifications/"


class InboxTestCase(VisitorTestCase):
    def nt(self, user, method, path="", body=None, expected=200):
        return self.data(self.call(user, method, BASE + path, body), expected)

    def count(self, user, path="") -> int:
        return self.nt(user, "get", path)["totalCount"]

    def account(self, expected=200, user=None, **changes):
        body = {
            "society_id": self.green.pk, "channel": "email", "sender": "office@green.example",
            "host": "smtp.green.example", "port": 587, "username": "office", "password": "s3cret", **changes,
        }
        return self.nt(user or self.admin, "post", "accounts/", body, expected)

    def bill(self, due_in: int = 10) -> int:
        fund = {"society_id": self.green.pk, "name": "General", "fund_type": "maintenance"}
        fund_id = self.data(self.call(self.admin, "post", "/api/v1/finance/funds/", fund), 201)["fundId"]
        category = {"society_id": self.green.pk, "name": "Upkeep"}
        category_id = self.data(
            self.call(self.admin, "post", "/api/v1/maintenance/categories/", category), 201
        )["categoryId"]
        body = {
            "flat_id": self.flat.pk, "fund_id": fund_id,
            "due_date": str(today(self.green) + dt.timedelta(days=due_in)),
            "lines": [{"category_id": category_id, "amount": "500.00"}],
        }
        with self.captureOnCommitCallbacks(execute=True):
            return self.data(self.call(
                self.admin, "post", "/api/v1/maintenance/bills/", body, HTTP_IDEMPOTENCY_KEY=uuid.uuid4().hex
            ), 201)["billId"]


class InboxTests(InboxTestCase):
    def test_a_message_is_kept_read_and_removed(self):
        self.device(self.resident, "phone-r")
        self.visit()
        self.assertEqual(self.nt(self.resident, "get", "unread-count/"), {"unread": 1})
        row = self.nt(self.resident, "get")["data"][0]
        self.assertEqual((row["category"], row["event"]), ("gate", "visit_registered"))
        pk = row["notificationId"]
        self.assertEqual(MemoryPushSender.sent[-1]["data"]["notificationId"], str(pk))
        self.assertEqual(self.count(self.admin), 0)
        self.nt(self.admin, "get", f"{pk}/", expected=404)
        self.nt(self.admin, "post", f"{pk}/read/", {}, 404)
        self.nt(self.admin, "delete", f"{pk}/", None, 404)
        self.nt(self.resident, "post", f"{pk}/read/", {})
        self.assertEqual(self.nt(self.resident, "get", "unread-count/"), {"unread": 0})
        self.nt(self.resident, "delete", f"{pk}/")
        self.assertEqual(self.count(self.resident), 0)
        self.assertTrue(Notification.objects.filter(pk=pk).exists())

    def test_old_and_unreachable_entries_are_hidden(self):
        self.visit()
        Notification.objects.update(created_at=timezone.now() - dt.timedelta(days=31))
        self.assertEqual(self.count(self.resident), 0)
        Notification.objects.update(created_at=timezone.now(), society=self.blue)
        self.assertEqual(self.count(self.resident), 0)

    def test_a_choice_is_honoured_but_an_approval_request_still_arrives(self):
        self.device(self.resident, "phone-r")
        self.nt(self.resident, "patch", "preferences/", {"category": "gate", "channel": "push", "enabled": False})
        self.visit()
        self.assertEqual([m["token"] for m in MemoryPushSender.sent], ["phone-r"])
        self.nt(self.resident, "patch", "preferences/", {"category": "billing", "channel": "push", "enabled": False})
        self.bill()
        self.assertEqual(len(MemoryPushSender.sent), 1)
        self.assertEqual(Notification.objects.filter(event="bill_issued").count(), 1)

    def test_a_payment_is_confirmed(self):
        bill = self.bill()
        with self.captureOnCommitCallbacks(execute=True):
            response = self.call(
                self.admin, "post", f"/api/v1/maintenance/bills/{bill}/payments/",
                {"amount": "200.00", "paid_on": str(today(self.green)), "method": "cash"},
                HTTP_IDEMPOTENCY_KEY="one",
            )
        self.data(response, 201)
        row = Notification.objects.get(event="payment_received")
        self.assertEqual((row.user, row.category), (self.resident, "billing"))
        self.assertIn("200.00", row.body)

    def test_a_fault_in_a_bill_message_leaves_the_bill(self):
        with patch("smly_apps.maintenance.notices.payers_of", side_effect=RuntimeError):
            self.assertTrue(self.bill())

    def test_a_request_succeeds_when_storing_fails(self):
        with patch("smly_apps.notifications.events.store", side_effect=RuntimeError):
            self.visit()
        self.assertEqual(Notification.objects.count(), 0)

    def test_socket_is_ones_own(self):
        session = self.session_of(self.resident)
        self.assertEqual(
            allowed_groups(NOTIFICATIONS, self.resident.pk, session), {f"user.{self.resident.pk}.notifications"}
        )

    def session_of(self, user) -> str:
        from smly_apps.accounts.models import UserSession

        self.call(user, "get", BASE)
        return str(UserSession.active_for(user).values_list("pk", flat=True).first())


@override_settings(PAYMENT_ENCRYPTION_KEYS=["mVn6p3yqk3c2gQ0mY0kqS1r8c1uE1m5z0m2w3x4y5zA="])
class DeliveryTests(InboxTestCase):
    def setUp(self):
        super().setUp()
        self.resident.email = "asha@example.com"
        self.resident.save()
        reachable = patch("smly_apps.notifications.email.public_host", return_value=True)
        reachable.start()
        self.addCleanup(reachable.stop)

    def status(self, channel="email") -> list:
        rows = NotificationDelivery.objects.filter(channel=channel).order_by("pk")
        return [(r.status, r.reason) for r in rows]

    def test_bills_go_by_the_societys_own_mail(self):
        self.bill()
        self.assertEqual(self.status(), [("skipped", "The society has no email account")])
        self.account()
        self.assertNotIn("s3cret", ChannelAccount.objects.get().secret)
        NotificationDelivery.objects.update(status="queued")
        sweep()
        sweep()
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual((mail.outbox[0].to, mail.outbox[0].from_email), (["asha@example.com"], "office@green.example"))
        self.assertIn("500.00", mail.outbox[0].body)

    def test_a_failure_is_retried_three_times(self):
        self.account()
        with patch("smly_apps.notifications.tasks.send_mail", side_effect=OSError("password=s3cret")) as send:
            self.bill()
            for _ in range(5):
                sweep()
        self.assertEqual(send.call_count, 4)
        self.assertEqual(self.status(), [("failed", "OSError")])

    def test_broker_down_is_swept(self):
        self.account()
        with patch("smly_apps.notifications.events.deliver.apply_async", side_effect=OSError):
            self.bill()
        self.assertEqual(self.status(), [("queued", "")])
        sweep()
        self.assertEqual(self.status(), [("sent", "")])

    def test_accounts_are_guarded(self):
        other = make_user("9100000009")
        make_member(other, Roles.society_admin, self.blue)
        self.account(403, self.resident)
        self.account(404, other)
        self.account(400, port=22)
        self.account(400, password=None)
        shown = self.account()[0]
        self.assertEqual({"password", "secret"} & set(shown), set())
        # The saved password is not sent to a new server without being typed again.
        body = {
            "society_id": self.green.pk, "channel": "email", "sender": "office@green.example",
            "host": "evil.example", "port": 587, "username": "office",
        }
        self.nt(self.admin, "post", "accounts/", body, 400)
        self.nt(self.admin, "post", "accounts/", {**body, "host": "smtp.green.example"})
        self.nt(other, "get", f"accounts/?society_id={self.green.pk}", expected=404)

    def test_reminders_on_the_chosen_days_and_only_once(self):
        self.bill(due_in=3)
        with self.captureOnCommitCallbacks(execute=True):
            send_due_reminders()
            send_due_reminders()
        self.assertEqual(Notification.objects.filter(event="bill_reminder_before").count(), 1)
        url = f"/api/v1/societies/{self.green.pk}/settings/"
        self.data(self.call(self.admin, "patch", url, {"due_reminders": False}))
        Notification.objects.filter(event="bill_reminder_before").delete()
        send_due_reminders()
        self.assertEqual(Notification.objects.filter(event="bill_reminder_before").count(), 0)


class HostTests(VisitorTestCase):
    def test_internal_addresses_are_refused(self):
        for host in ("localhost", "127.0.0.1", "10.0.0.5", "169.254.169.254", "192.168.1.1"):
            with self.subTest(host=host):
                self.assertFalse(public_host(host, 587))
        self.assertTrue(public_host("8.8.8.8", 587))
