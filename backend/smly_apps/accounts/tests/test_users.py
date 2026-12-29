from smly_apps.accounts.models import UserSession
from smly_apps.residents.tests.base import USERS, ResidentTestCase
from smly_apps.testsupport.factories import access_token_for


class UsersTests(ResidentTestCase):
    def setUp(self):
        super().setUp()
        self.add("9200000001")
        self.person = self.user_of("9200000001")
        self.url = f"{USERS}{self.person.pk}/"

    def ids(self, user) -> set:
        return {row["userId"] for row in self.data(self.call(user, "get", f"{USERS}?limit=100"))["data"]}

    def test_reach(self):
        self.assertIn(self.person.pk, self.ids(self.admin))
        self.assertNotIn(self.nobody.pk, self.ids(self.admin))
        self.assertNotIn(self.rwp.pk, self.ids(self.admin))
        self.assertIn(self.nobody.pk, self.ids(self.rwp))
        self.assertNotIn(self.person.pk, self.ids(self.blue_admin))
        self.data(self.call(self.blue_admin, "get", self.url), 404)
        self.data(self.call(self.blue_admin, "patch", self.url, {"name": "X"}), 404)
        for user in (self.guard, self.owner, self.person):
            self.data(self.call(user, "get", USERS), 403)

    def test_admin_may_correct_a_name_only(self):
        self.assertEqual(self.data(self.call(self.admin, "patch", self.url, {"name": "Fixed"}))["name"], "Fixed")
        for body in ({"phone": "9200000002"}, {"email": "a@b.com"}):
            self.data(self.call(self.admin, "patch", self.url, body), 400)
        self.data(self.call(self.admin, "patch", self.url, {"is_active": False}), 403)
        self.data(self.call(self.admin, "delete", self.url), 403)
        self.data(self.call(self.admin, "post", USERS, {"name": "N", "phone": "9200000003"}), 403)

    def test_admin_cannot_rename_someone_who_is_also_elsewhere(self):
        self.add("9200000001", self.blue_flat, user=self.blue_admin)
        for admin in (self.admin, self.blue_admin):
            self.data(self.call(admin, "get", self.url))
            self.data(self.call(admin, "patch", self.url, {"name": "X"}), 403)
        self.data(self.call(self.rwp, "patch", self.url, {"name": "By RWP"}))

    def test_admin_cannot_rename_rwp_or_platform_staff(self):
        self.add("9100000001", self.second)
        url = f"{USERS}{self.rwp.pk}/"
        self.data(self.call(self.admin, "patch", url, {"name": "X"}), 403)
        self.person.is_staff = True
        self.person.save()
        self.data(self.call(self.admin, "patch", self.url, {"name": "X"}), 403)

    def test_rwp_creates_deactivates_and_reactivates(self):
        created = self.data(self.call(self.rwp, "post", USERS, {"name": "N", "phone": "9200000003"}), 201)
        self.data(self.call(self.rwp, "post", USERS, {"name": "N", "phone": "9200000003"}), 409)
        access_token_for(self.person)
        self.data(self.call(self.rwp, "delete", self.url))
        self.assertFalse(UserSession.active_for(self.person).exists())
        self.person.refresh_from_db()
        self.assertFalse(self.person.is_active)
        self.data(self.call(self.rwp, "patch", self.url, {"is_active": True}))
        self.data(self.call(self.rwp, "delete", f"{USERS}{self.rwp.pk}/"), 400)
        self.assertTrue(created["userId"])
