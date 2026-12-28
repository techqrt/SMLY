from smly_apps.organizations.tests.base import OrganizationTestCase
from smly_apps.units.models import Building, Flat, Floor, Wing

UNITS = "/api/v1/units/"


class UnitTestCase(OrganizationTestCase):
    """Green has a building with a wing; Blue has a building with floors directly."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.blue_admin = make_admin(cls)
        cls.tower = Building.objects.create(society=cls.green, name="Tower")
        cls.wing = Wing.objects.create(society=cls.green, building=cls.tower, name="A")
        cls.floor = Floor.objects.create(society=cls.green, building=cls.tower, wing=cls.wing, number=1)
        cls.flat = Flat.objects.create(
            society=cls.green, building=cls.tower, wing=cls.wing, floor=cls.floor, number="101"
        )
        cls.block = Building.objects.create(society=cls.blue, name="Block")
        cls.blue_floor = Floor.objects.create(society=cls.blue, building=cls.block, number=1)
        cls.blue_flat = Flat.objects.create(
            society=cls.blue, building=cls.block, floor=cls.blue_floor, number="101"
        )

    def post(self, path: str, data: dict, user=None, expected: int = 201, **headers):
        return self.data(self.call(user or self.admin, "post", UNITS + path, data, **headers), expected)

    def patch(self, path: str, data: dict, user=None, expected: int = 200):
        return self.data(self.call(user or self.admin, "patch", UNITS + path, data), expected)

    def delete(self, path: str, user=None, expected: int = 200):
        return self.data(self.call(user or self.admin, "delete", UNITS + path), expected)

    def get(self, path: str, user=None, expected: int = 200):
        return self.data(self.call(user or self.admin, "get", UNITS + path), expected)


def make_admin(cls):
    from smly.constants import Roles
    from smly_apps.testsupport.factories import make_member, make_user

    user = make_user("9100000006", name="Blue Admin")
    make_member(user, Roles.society_admin, cls.blue)
    return user
