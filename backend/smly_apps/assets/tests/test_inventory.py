import threading
import uuid
from decimal import Decimal
from unittest import mock

from django.db import connection
from django.test import TransactionTestCase

from smly_apps.assets.models import InventoryItem, InventoryTransaction
from smly_apps.complaints.tests.test_complaints import ComplaintTestCase
from smly_apps.notifications.models import Notification

BASE = "/api/v1/assets/inventory/"


class InventoryTests(ComplaintTestCase):
    def setUp(self):
        super().setUp()
        self.item = self.new_item()["itemId"]

    def inv(self, user, method, path="", body=None, expected=200):
        with self.captureOnCommitCallbacks(execute=True):
            return self.data(self.call(user, method, BASE + path, body), expected)

    def new_item(self, name="Tube light", user=None, expected=201, **changes):
        body = {"society_id": self.green.pk, "name": name, "unit": "pcs", "minimum_quantity": "5", **changes}
        return self.inv(user or self.admin, "post", "", body, expected)

    def move(self, direction, quantity, user=None, expected=201, key=None, **extra):
        path = f"{BASE}{self.item}/stock-{direction}/"
        with self.captureOnCommitCallbacks(execute=True):
            response = self.call(
                user or self.admin, "post", path, {"quantity": quantity, **extra},
                HTTP_IDEMPOTENCY_KEY=key or uuid.uuid4().hex,
            )
        return self.data(response, expected)

    def alerts(self) -> int:
        return Notification.objects.filter(event="asset_stock_low", user=self.admin).count()

    def test_stock_and_history(self):
        self.assertEqual(self.move("in", "20")["quantity"], "20.00")
        self.assertEqual(self.move("out", "2.5", self.worker, note="Lobby")["quantity"], "17.50")
        self.move("out", "18", expected=409)
        rows = self.inv(self.admin, "get", "transactions/")["data"]
        self.assertEqual(
            [(row["direction"], row["balanceAfter"]) for row in rows], [("out", "17.50"), ("in", "20.00")]
        )

    def test_low_stock_is_told_once_until_topped_up(self):
        self.move("in", "10")
        self.assertEqual(self.alerts(), 1)
        self.assertTrue(self.move("out", "5")["isLow"])
        self.move("out", "1")
        self.assertEqual(self.alerts(), 2)
        self.move("in", "10")
        self.move("out", "10")
        self.assertEqual(self.alerts(), 3)

    def test_an_alert_fault_does_not_lose_the_stock_record(self):
        self.move("in", "6")
        with mock.patch("smly_apps.notifications.events.store", side_effect=RuntimeError):
            with self.assertLogs("smly_apps.assets.views.inventory", "ERROR"):
                self.move("out", "2")
        self.assertEqual(InventoryItem.objects.get().quantity, Decimal("4"))
        self.move("out", "1")
        self.assertEqual(self.alerts(), 2)

    def test_who_and_what_is_refused(self):
        self.move("in", "1", self.worker, 403)
        self.new_item("Paint", self.worker, 403)
        self.inv(self.worker, "get", "transactions/", expected=403)
        self.assertEqual(self.inv(self.worker, "get")["totalCount"], 1)
        for user in (self.resident, self.watch):
            self.inv(user, "get", expected=403)
            self.move("out", "1", user, 403)
        self.new_item("TUBE LIGHT", expected=409)
        self.new_item("Paint", society_id=self.blue.pk, expected=404)
        self.move("in", "0", expected=400)
        self.move("out", "1", self.worker, 400)
        self.move("in", "1", expected=404, asset_id=999999)
        self.inv(self.admin, "patch", f"{self.item}/", {"is_active": False})
        self.move("in", "1", expected=409)
        self.inv(self.worker, "get", f"{self.item}/", expected=404)


    def test_a_request_sent_twice_is_recorded_once(self):
        self.move("in", "10", key="a")
        self.move("in", "10", key="a", expected=200)
        self.move("in", "11", key="a", expected=409)
        self.inv(self.admin, "post", f"{self.item}/stock-in/", {"quantity": "1"}, 400)
        self.assertEqual(InventoryTransaction.objects.count(), 1)

    def test_a_count_corrects_the_stock(self):
        self.move("in", "10")
        body = {"quantity": "7", "note": "Counted"}
        self.inv(self.worker, "post", f"{self.item}/adjust/", body, 403)
        self.inv(self.admin, "post", f"{self.item}/adjust/", {"quantity": "7"}, 400)
        self.assertEqual(self.inv(self.admin, "post", f"{self.item}/adjust/", body, 201)["quantity"], "7.00")
        self.inv(self.admin, "post", f"{self.item}/adjust/", body, 409)
        row = self.inv(self.admin, "get", "transactions/")["data"][0]
        self.assertEqual((row["direction"], row["quantity"], row["isAdjustment"]), ("out", "3.00", True))

    def test_the_unit_and_the_most_it_holds(self):
        InventoryItem.objects.update(quantity=Decimal("9999999999"))
        self.move("in", "1", expected=409)
        InventoryItem.objects.update(quantity=Decimal("0"))
        self.inv(self.admin, "patch", f"{self.item}/", {"unit": "box"})
        self.move("in", "1")
        self.inv(self.admin, "patch", f"{self.item}/", {"unit": "pcs"}, 409)

    def test_low_items_are_told_when_added_and_can_be_listed(self):
        self.assertEqual(self.alerts(), 1)
        self.new_item("Paint", minimum_quantity=None)
        self.assertEqual(self.inv(self.admin, "get", "?filter_key=isLow&filter_value=true")["totalCount"], 1)
        self.assertEqual(self.inv(self.admin, "get", "?filter_key=isLow&filter_value=false")["totalCount"], 1)


class IssueTogetherTests(TransactionTestCase):
    serialized_rollback = True

    def test_the_same_stock_is_not_issued_twice(self):
        from smly.constants import Roles
        from smly_apps.assets.dataclasses.request import StockRequest
        from smly_apps.assets.views.inventory import InventoryView
        from smly_apps.common.tenancy import build_scope
        from smly_apps.testsupport.factories import make_member, make_society, make_user

        society = make_society("RWP", "STOCK")
        admin = make_user("9100000002")
        make_member(admin, Roles.society_admin, society)
        item = InventoryItem.objects.create(society=society, name="Fuse", unit="pcs", quantity=Decimal("5"))
        results, barrier = [], threading.Barrier(2)

        def run():
            try:
                scope = build_scope(admin)
                barrier.wait()
                request = StockRequest(Decimal("4"), "", None)
                InventoryView().move_extract(request, uuid.uuid4().hex, scope, admin, item.pk, "out")
                results.append("issued")
            except Exception as error:
                results.append(type(error).__name__)
            finally:
                connection.close()

        threads = [threading.Thread(target=run) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=20)
        item.refresh_from_db()
        self.assertEqual(sorted(results), ["Conflict", "issued"])
        self.assertEqual((item.quantity, InventoryTransaction.objects.count()), (Decimal("1"), 1))
