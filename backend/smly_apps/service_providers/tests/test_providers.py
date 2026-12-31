from smly.constants import Roles
from smly_apps.access.models import Membership
from smly_apps.accounts.models import User
from smly_apps.audit.models import AuditLog
from smly_apps.testsupport.factories import make_member, make_user
from smly_apps.maintenance.tests.test_maintenance import make_flats
from smly_apps.visitors.tests.test_visitors import VisitorTestCase, make_resident

BASE = "/api/v1/service-providers/"
PHONE = "9700000001"


class ProviderTestCase(VisitorTestCase):
    def sp(self, user, method, path="", body=None, expected=200):
        return self.data(self.call(user, method, BASE + path, body), expected)

    def category(self, expected=201, user=None, name="Plumbing", society=None):
        body = {"society_id": (society or self.green).pk, "name": name}
        return self.sp(user or self.admin, "post", "categories/", body, expected)

    def provider(self, expected=201, user=None, society=None, phone=PHONE, **changes):
        body = {
            "society_id": (society or self.green).pk, "business_name": "Raju Works",
            "contact_person": "Raju", "phone": phone, "confirm": True, **changes,
        }
        return self.sp(user or self.admin, "post", "", body, expected)

    def service(self, provider_id, category_id, expected=201, user=None, **changes):
        body = {"category_id": category_id, "name": "Tap repair", "price": "250.00", **changes}
        return self.sp(user or self.admin, "post", f"{provider_id}/services/", body, expected)

    def account(self) -> User:
        return User.objects.get(phone__endswith=PHONE)

    def count(self, user, path="") -> int:
        return self.sp(user, "get", path)["totalCount"]


class ProviderTests(ProviderTestCase):
    def test_admin_builds_the_list_and_residents_read_it(self):
        category = self.category()["categoryId"]
        self.category(409, name="plumbing")
        provider = self.provider()["providerId"]
        self.provider(409)
        row = self.service(provider, category)
        self.assertEqual((row["price"], row["categoryName"], row["priceUnit"]), ("250.00", "Plumbing", "visit"))
        self.service(provider, category, 400, price=250)
        self.assertIsNone(self.service(provider, category, price=None, name="Survey")["price"])
        self.assertEqual(self.count(self.resident), 1)
        self.assertEqual(self.count(self.resident, f"?filter_key=categoryId&filter_value={category}"), 1)
        self.assertEqual(self.count(self.resident, "?filter_key=categoryId&filter_value=999999"), 0)
        self.assertEqual(self.count(self.watch, f"{provider}/services/"), 2)
        self.assertNotIn("userId", self.sp(self.resident, "get", f"{provider}/"))
        self.assertTrue(AuditLog.objects.filter(action="provider_added", actor=self.admin).exists())

    def test_only_managers_write(self):
        category = self.category()["categoryId"]
        provider = self.provider()["providerId"]
        service = self.service(provider, category)["serviceId"]
        for user in (self.resident, self.watch, self.nobody):
            self.category(403, user, "Painting")
            self.provider(403, user, phone="9700000002")
            self.service(provider, category, 403, user)
            self.sp(user, "patch", f"{provider}/", {"address": "x"}, 403)
            self.sp(user, "delete", f"services/{service}/", None, 403)
            self.sp(user, "delete", f"categories/{category}/", None, 403)
        self.sp(self.admin, "patch", f"{provider}/", {"phone": "9700000009"}, 400)
        self.provider(400, phone="")

    def test_withdrawn_things_are_hidden_and_refused(self):
        category = self.category()["categoryId"]
        provider = self.provider()["providerId"]
        service = self.service(provider, category)["serviceId"]
        self.sp(self.admin, "delete", f"services/{service}/")
        self.assertEqual(self.count(self.resident, f"{provider}/services/"), 0)
        self.assertEqual(self.count(self.admin, f"{provider}/services/"), 1)
        self.sp(self.admin, "delete", f"categories/{category}/")
        self.assertEqual(self.count(self.resident, "categories/"), 0)
        self.service(provider, category, 409)
        self.sp(self.admin, "delete", f"{provider}/")
        self.assertEqual(self.count(self.resident), 0)
        self.sp(self.resident, "get", f"{provider}/", expected=404)
        self.assertEqual(self.count(self.admin), 1)
        self.service(provider, category, 409)

    def test_another_society_sees_and_touches_nothing(self):
        category = self.category()["categoryId"]
        provider = self.provider()["providerId"]
        service = self.service(provider, category)["serviceId"]
        other = make_user("9100000009")
        make_member(other, Roles.society_admin, self.blue)
        self.assertEqual((self.count(other), self.count(other, "categories/")), (0, 0))
        for method, path, body in (
            ("get", f"{provider}/", None), ("get", f"{provider}/services/", None),
            ("patch", f"{provider}/", {"address": "x"}), ("delete", f"{provider}/", None),
            ("patch", f"services/{service}/", {"name": "x"}), ("get", f"categories/{category}/", None),
            ("patch", f"categories/{category}/", {"name": "x"}),
        ):
            self.sp(other, method, path, body, 404)
        self.provider(404, other)
        theirs = self.category(user=other, society=self.blue)["categoryId"]
        self.service(provider, theirs, 404)


class SignInTests(ProviderTestCase):
    def test_the_role_follows_the_record(self):
        provider = self.provider()["providerId"]
        held = Membership.objects.filter(user=self.account(), role__code=Roles.service_provider)
        self.assertEqual(held.filter(is_active=True).count(), 1)
        self.sp(self.admin, "delete", f"{provider}/")
        self.assertFalse(held.filter(is_active=True).exists())
        self.sp(self.account(), "get", expected=403)
        self.sp(self.admin, "patch", f"{provider}/", {"is_active": True})
        self.assertTrue(held.filter(is_active=True).exists())

    def test_one_person_serving_two_societies(self):
        first = self.provider()["providerId"]
        admin = make_user("9100000009")
        make_member(admin, Roles.society_admin, self.blue)
        second = self.provider(user=admin, society=self.blue)["providerId"]
        self.assertEqual(self.count(self.account()), 2)
        self.sp(self.admin, "delete", f"{first}/")
        self.assertEqual([row["providerId"] for row in self.sp(self.account(), "get")["data"]], [second])

    def test_a_provider_sees_only_themself(self):
        self.provider()
        other = self.provider(phone="9700000002", business_name="Other")["providerId"]
        make_flats(self.green, ["901"])
        account = self.account()
        self.assertEqual(self.count(account), 1)
        self.sp(account, "get", f"{other}/", expected=404)
        self.sp(account, "get", f"{other}/services/", expected=404)
        self.provider(403, account, phone="9700000003")
        # The membership opens nothing else of the society.
        for url in (
            "/api/v1/users/residents/", "/api/v1/users/staff/", "/api/v1/visitors/", "/api/v1/finance/expenses/",
            "/api/v1/finance/funds/", "/api/v1/maintenance/bills/", "/api/v1/maintenance/my-bills/",
            "/api/v1/gate-operations/deliveries/", "/api/v1/security/gates/",
        ):
            with self.subTest(url=url):
                self.data(self.call(account, "get", url), 403)
        for url in ("/api/v1/users/invitations/", "/api/v1/payments/my-transactions/"):
            with self.subTest(url=url):
                response = self.call(account, "get", url)
                self.assertTrue(response.status_code == 403 or not response.json()["data"].get("data"), url)

    def test_a_resident_who_is_also_a_provider_keeps_both(self):
        flat = make_flats(self.green, ["901"])[0]
        person = make_resident(self.green, flat, PHONE)
        self.provider(phone=PHONE)
        self.provider(phone="9700000002")
        self.assertEqual(self.count(person), 2)
