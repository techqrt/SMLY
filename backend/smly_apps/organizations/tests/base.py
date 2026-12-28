from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient

from smly.constants import Roles
from smly_apps.testsupport.factories import access_token_for, make_member, make_society, make_user

SUPER = "/api/v1/super-admin/"
SOCIETIES = "/api/v1/societies/"


class OrganizationTestCase(TestCase):
    """RWP with two societies, plus a second organization to prove isolation."""

    @classmethod
    def setUpTestData(cls):
        cls.green = make_society("RWP", "GREEN")
        cls.blue = make_society("RWP", "BLUE")
        cls.other = make_society("Elsewhere", "OTHER")
        cls.organization = cls.green.organization

        cls.rwp = make_user("9100000001")
        make_member(cls.rwp, Roles.rwp_super_admin, organization=cls.organization)
        cls.admin = make_user("9100000002", name="Green Admin")
        cls.admin_membership = make_member(cls.admin, Roles.society_admin, cls.green)
        cls.owner = make_user("9100000003")
        make_member(cls.owner, Roles.owner, cls.green)
        cls.guard = make_user("9100000004")
        make_member(cls.guard, Roles.guard, cls.green)
        cls.nobody = make_user("9100000005")

    def setUp(self):
        cache.clear()

    def call(self, user, method: str, url: str, data: dict | None = None, **headers):
        client = APIClient()
        if user:
            client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token_for(user)}")
        return getattr(client, method)(url, data, format="json", **headers) if data is not None else getattr(
            client, method
        )(url, **headers)

    def data(self, response, expected: int = 200):
        self.assertEqual(response.status_code, expected, response.content)
        return response.json().get("data")

    def names(self, user, url: str) -> list:
        return [row["name"] for row in self.data(self.call(user, "get", url))["data"]]
