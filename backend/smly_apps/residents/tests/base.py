from smly_apps.access.models import Membership
from smly_apps.accounts.models import User
from smly_apps.residents.models import Occupancy
from smly_apps.units.models import Flat
from smly_apps.units.tests.base import UnitTestCase

USERS = "/api/v1/users/"
UNITS = "/api/v1/units/"


class ResidentTestCase(UnitTestCase):
    """Green has flats 101 and 102; Blue has its own."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.second = Flat.objects.create(
            society=cls.green, building=cls.tower, wing=cls.wing, floor=cls.floor, number="102"
        )

    def add(self, phone: str, flat=None, relation: str = "owner", user=None, expected: int = 201, **extra):
        body = {"flat_id": (flat or self.flat).pk, "name": f"Person {phone}", "phone": phone,
                "relation": relation, **extra}
        if relation == "owner":
            body.setdefault("lives_here", True)
        return self.data(self.call(user or self.admin, "post", f"{USERS}residents/", body), expected)

    def family(self, resident_id: int, phone: str, user=None, expected: int = 201, **extra):
        body = {"name": "Relative", "phone": phone, **extra}
        url = f"{USERS}residents/{resident_id}/family-members/"
        return self.data(self.call(user or self.admin, "post", url, body), expected)

    def user_of(self, phone: str) -> User:
        return User.objects.get(phone=f"+91{phone}")

    def roles(self, phone: str) -> list:
        return sorted(
            Membership.objects.filter(user=self.user_of(phone), society=self.green, is_active=True)
            .values_list("role__code", flat=True)
        )

    def status(self) -> dict:
        rows = self.data(self.call(self.admin, "get", f"{UNITS}occupancy-summary/"))
        return rows[0]

    def current(self, **filters) -> int:
        return Occupancy.objects.filter(end_date__isnull=True, **filters).count()
