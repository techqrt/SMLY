import datetime as dt
import threading

from django.db import connection
from django.test import TransactionTestCase
from rest_framework.test import APIClient

from smly.constants import Roles
from smly_apps.access.models import Membership
from smly_apps.audit.models import AuditLog
from smly_apps.common.tenancy import build_scope
from smly_apps.residents.dataclasses.request import CreateResidentRequest
from smly_apps.residents.models import Occupancy, Resident
from smly_apps.residents.tests.base import UNITS, USERS, ResidentTestCase
from smly_apps.residents.views.resident import ResidentView
from smly_apps.testsupport.factories import access_token_for, make_member, make_society, make_user
from smly_apps.units.models import Building, Flat, Floor


class RegistrationTests(ResidentTestCase):
    def test_add_owner_gives_access_at_once(self):
        data = self.add("9200000001", emergency_contact_name="Asha", emergency_contact_phone="9200000009")
        self.assertEqual((data["name"], data["phone"]), ("Person 9200000001", "+919200000001"))
        self.assertEqual(data["emergencyContactName"], "Asha")
        self.assertEqual([(o["flatNumber"], o["relation"]) for o in data["occupancies"]], [("101", "owner")])
        self.assertEqual(self.roles("9200000001"), [Roles.owner])
        self.assertTrue(AuditLog.objects.filter(action="occupancy_started").exists())

    def test_one_resident_per_person_and_flat(self):
        first = self.add("9200000001")
        self.add("9200000001", expected=409)
        second = self.add("9200000001", self.second, "tenant")
        self.assertEqual(first["residentId"], second["residentId"])
        self.assertEqual(self.roles("9200000001"), [Roles.owner, Roles.tenant])

    def test_an_owner_needs_lives_here(self):
        body = {"flat_id": self.flat.pk, "name": "Away", "phone": "9200000050", "relation": "owner"}
        url = f"{USERS}residents/"
        for kind in ("json", "multipart"):
            client = APIClient()
            client.credentials(HTTP_AUTHORIZATION=f"Bearer {access_token_for(self.admin)}")
            response = client.post(url, body, format=kind)
            self.assertEqual(response.status_code, 400, response.content)
            self.assertIn("lives_here", response.content.decode())
        self.data(self.call(self.admin, "post", url, {**body, "relation": "tenant"}), 201)

    def test_bad_input(self):
        self.add("9200000001", relation="family", expected=400)
        self.add("9200000001", relation="tenant", lives_here=False, expected=400)
        tomorrow = (dt.date.today() + dt.timedelta(days=2)).isoformat()
        self.add("9200000001", start_date=tomorrow, expected=400)
        self.add("9200000001", email="a@example.com", expected=400)
        self.assertEqual(Resident.objects.count(), 0)

    def test_who_may_manage(self):
        for user in (self.guard, self.owner, self.nobody):
            self.add("9200000001", user=user, expected=403)
            self.data(self.call(user, "get", f"{USERS}residents/"), 403)
        self.add("9200000001", user=self.blue_admin, expected=404)
        self.add("9200000001", self.blue_flat, expected=404)
        self.add("9200000001", user=self.rwp)

    def test_another_society_cannot_be_reached(self):
        mine = self.add("9200000001")["residentId"]
        url = f"{USERS}residents/{mine}/"
        self.data(self.call(self.blue_admin, "get", url), 404)
        self.data(self.call(self.blue_admin, "delete", url), 404)
        body = {"flat_id": self.blue_flat.pk, "relation": "owner", "lives_here": True}
        self.data(self.call(self.admin, "post", f"{url}assign-flat/", body), 404)
        self.data(self.call(self.rwp, "post", f"{url}assign-flat/", body), 404)
        listing = self.data(self.call(self.blue_admin, "get", f"{USERS}residents/"))
        self.assertEqual(listing["totalCount"], 0)

    def test_list_search_and_update(self):
        mine = self.add("9200000001")["residentId"]
        found = self.data(self.call(self.admin, "get", f"{USERS}residents/?search_key=9200000001"))
        self.assertEqual([row["residentId"] for row in found["data"]], [mine])
        url = f"{USERS}residents/{mine}/"
        data = self.data(self.call(self.admin, "patch", url, {"emergency_contact_name": "Ravi"}))
        self.assertEqual(data["emergencyContactName"], "Ravi")
        self.data(self.call(self.admin, "patch", url, {"name": "Other"}), 400)


class MovementTests(ResidentTestCase):
    def test_remove_ends_family_and_roles_and_keeps_history(self):
        owner = self.add("9200000001")["residentId"]
        self.family(owner, "9200000002")
        self.assertEqual(self.roles("9200000002"), [Roles.family_member])
        self.data(self.call(self.admin, "delete", f"{USERS}residents/{owner}/"))
        self.assertEqual(self.current(), 0)
        self.assertEqual((self.roles("9200000001"), self.roles("9200000002")), ([], []))
        history = self.data(self.call(self.admin, "get", f"{UNITS}flats/{self.flat.pk}/history/"))
        self.assertEqual(history["totalCount"], 2)
        self.assertTrue(all(row["endDate"] for row in history["data"]))
        self.add("9200000001")
        self.assertEqual(self.roles("9200000001"), [Roles.owner])

    def test_a_role_stays_while_another_flat_needs_it(self):
        resident = self.add("9200000001")["residentId"]
        self.add("9200000001", self.second)
        self.data(self.call(
            self.admin, "post", f"{USERS}residents/{resident}/transfer-flat/",
            {"from_flat_id": self.second.pk, "flat_id": self.flat.pk},
        ), 409)
        self.assertEqual(self.current(), 2)
        self.assertEqual(self.roles("9200000001"), [Roles.owner])

    def test_transfer_takes_the_family_along(self):
        tenant = self.add("9200000001", relation="tenant", start_date="2026-01-01")["residentId"]
        self.family(tenant, "9200000002", can_pay_bills=True)
        url = f"{USERS}residents/{tenant}/transfer-flat/"
        body = {"from_flat_id": self.flat.pk, "flat_id": self.second.pk}
        self.data(self.call(self.admin, "post", url, {**body, "date": "2025-12-01"}), 400)
        data = self.data(self.call(self.admin, "post", url, body))
        self.assertEqual([o["flatNumber"] for o in data["occupancies"]], ["102"])
        self.assertEqual(self.current(flat=self.flat), 0)
        member = Occupancy.objects.get(flat=self.second, relation="family", end_date__isnull=True)
        self.assertTrue(member.can_pay_bills)
        self.assertEqual(member.sponsor.resident_id, tenant)
        self.assertEqual(self.roles("9200000002"), [Roles.family_member])
        self.data(self.call(self.admin, "post", url, body), 400)

    def test_flat_with_people_cannot_be_deactivated(self):
        resident = self.add("9200000001")["residentId"]
        self.data(self.call(self.admin, "delete", f"{UNITS}flats/{self.flat.pk}/"), 409)
        self.data(self.call(self.admin, "delete", f"{USERS}residents/{resident}/"))
        self.data(self.call(self.admin, "delete", f"{UNITS}flats/{self.flat.pk}/"))
        self.add("9200000002", expected=409)

    def test_status_counts(self):
        self.assertEqual(
            self.status(),
            {"societyId": self.green.pk, "totalFlats": 2, "rented": 0, "ownerOccupied": 0, "vacant": 2},
        )
        self.add("9200000001", lives_here=False)
        self.assertEqual(self.status()["vacant"], 2)
        self.add("9200000002", relation="tenant")
        self.add("9200000003", self.second)
        summary = self.status()
        self.assertEqual((summary["rented"], summary["ownerOccupied"], summary["vacant"]), (1, 1, 0))
        url = f"{UNITS}occupancy-summary/?society_id={self.blue.pk}"
        self.data(self.call(self.admin, "get", url), 404)
        self.data(self.call(self.guard, "get", f"{UNITS}occupancy-summary/"), 403)


class LeaveFlatTests(ResidentTestCase):
    def setUp(self):
        super().setUp()
        self.resident = self.add("9200000001", start_date="2026-01-01")["residentId"]
        self.add("9200000001", self.second)
        self.family(self.resident, "9200000002", flat_id=self.flat.pk)
        self.url = f"{USERS}residents/{self.resident}/leave-flat/"

    def leave(self, flat, user=None, expected: int = 200, **extra):
        body = {"flat_id": flat.pk, **extra}
        return self.data(self.call(user or self.admin, "post", self.url, body), expected)

    def test_one_flat_ends_and_the_other_stays(self):
        data = self.leave(self.flat)
        self.assertEqual([o["flatNumber"] for o in data["occupancies"]], ["102"])
        self.assertEqual(self.current(flat=self.flat), 0)
        self.assertEqual((self.roles("9200000001"), self.roles("9200000002")), ([Roles.owner], []))
        self.assertEqual(self.leave(self.second)["occupancies"], [])
        self.assertEqual(self.roles("9200000001"), [])

    def test_refusals(self):
        self.leave(self.flat, expected=400, date="2025-12-31")
        self.leave(self.blue_flat, expected=400)
        for user in (self.guard, self.user_of("9200000001")):
            self.leave(self.flat, user, 403)
        self.leave(self.flat, self.blue_admin, 404)
        self.assertEqual(self.current(), 3)


class TypedDetailTests(ResidentTestCase):
    """A number that already has an account must not tell a resident whose it is."""

    def setUp(self):
        super().setUp()
        make_user("9200000009", name="Real Name", email="real@example.com")
        self.resident = self.add("9200000001")["residentId"]
        self.me = self.user_of("9200000001")

    def test_a_resident_sees_only_what_was_typed(self):
        url = f"{USERS}residents/{self.resident}/family-members/"
        added = self.family(self.resident, "9200000009", self.me)
        changed = self.data(self.call(
            self.me, "patch", f"{USERS}family-members/{added['occupancyId']}/", {"can_pay_bills": True}
        ))
        listed = self.data(self.call(self.me, "get", url))[0]
        for row in (added, changed, listed):
            self.assertEqual((row["name"], row["phone"], row["email"]), ("Relative", "+919200000009", None))
        flat = self.data(self.call(self.me, "get", f"{UNITS}flats/{self.flat.pk}/residents/"))
        self.assertIn("Relative", [row["name"] for row in flat])
        self.assertNotIn("Real Name", [row["name"] for row in flat])

    def test_staff_see_what_this_society_typed(self):
        self.family(self.resident, "9200000009", self.me)
        row = self.data(self.call(self.admin, "get", f"{USERS}residents/{self.resident}/family-members/"))[0]
        self.assertEqual((row["name"], row["phone"], row["email"]), ("Relative", "+919200000009", None))
        person = self.user_of("9200000009").pk
        for user, name in ((self.admin, "Relative"), (self.rwp, "Real Name")):
            self.assertEqual(self.data(self.call(user, "get", f"{USERS}{person}/"))["name"], name)

    def test_typed_details_follow_to_another_flat(self):
        url = f"{USERS}residents/{self.resident}/assign-flat/"
        self.data(self.call(self.admin, "post", url, {"flat_id": self.second.pk, "relation": "owner", "lives_here": True}))
        self.assertEqual(
            set(Occupancy.objects.values_list("entered_name", "entered_contact")),
            {("Person 9200000001", "+919200000001")},
        )


class FamilyTests(ResidentTestCase):
    def setUp(self):
        super().setUp()
        self.resident = self.add("9200000001")["residentId"]
        self.me = self.user_of("9200000001")

    def test_owner_manages_own_family(self):
        member = self.family(self.resident, "9200000002", self.me)
        url = f"{USERS}family-members/{member['occupancyId']}/"
        data = self.data(self.call(self.me, "patch", url, {"can_approve_visitors": True}))
        self.assertTrue(data["canApproveVisitors"])
        listing = self.data(self.call(self.me, "get", f"{USERS}residents/{self.resident}/family-members/"))
        self.assertEqual(len(listing), 1)
        self.data(self.call(self.me, "delete", url))
        self.data(self.call(self.me, "delete", url), 404)
        self.assertEqual(self.roles("9200000002"), [])

    def test_others_cannot_touch_it(self):
        member = self.family(self.resident, "9200000002", self.me)
        other = self.add("9200000003", self.second)["residentId"]
        neighbour = self.user_of("9200000003")
        url = f"{USERS}family-members/{member['occupancyId']}/"
        for user in (neighbour, self.user_of("9200000002"), self.guard, self.blue_admin):
            self.family(self.resident, "9200000004", user, expected=404)
            self.data(self.call(user, "patch", url, {"can_pay_bills": True}), 404)
            self.data(self.call(user, "delete", url), 404)
        self.family(other, "9200000004", self.me, expected=404)

    def test_rules(self):
        self.family(self.resident, "9200000001", expected=409)
        away = self.add("9200000003", self.second, lives_here=False)["residentId"]
        self.family(away, "9200000004", expected=400)
        self.add("9200000001", self.second)
        self.family(self.resident, "9200000004", expected=400)
        self.family(self.resident, "9200000004", flat_id=self.second.pk)


class ResidentAccessTests(ResidentTestCase):
    def setUp(self):
        super().setUp()
        resident = self.add("9200000001")["residentId"]
        self.family(resident, "9200000002")
        self.me = self.user_of("9200000001")
        self.relative = self.user_of("9200000002")

    def test_residents_see_only_their_own_flat(self):
        for user in (self.me, self.relative):
            listing = self.data(self.call(user, "get", f"{UNITS}flats/"))
            self.assertEqual([row["flatId"] for row in listing["data"]], [self.flat.pk])
            self.data(self.call(user, "get", f"{UNITS}flats/{self.flat.pk}/"))
            self.data(self.call(user, "get", f"{UNITS}flats/{self.second.pk}/"), 404)
            self.data(self.call(user, "get", f"{UNITS}buildings/"), 403)
            self.data(self.call(user, "patch", f"{UNITS}flats/{self.flat.pk}/", {"number": "1"}), 403)
            self.data(self.call(user, "get", f"{UNITS}flats/{self.flat.pk}/history/"), 403)

    def test_residents_see_names_without_contacts(self):
        rows = self.data(self.call(self.relative, "get", f"{UNITS}flats/{self.flat.pk}/residents/"))
        self.assertEqual(set(rows[0]), {"name", "relation", "livesHere"})
        self.assertEqual(len(rows), 2)
        self.data(self.call(self.relative, "get", f"{UNITS}flats/{self.second.pk}/residents/"), 404)
        full = self.data(self.call(self.admin, "get", f"{UNITS}flats/{self.flat.pk}/residents/"))
        self.assertIn("phone", full[0])
        self.data(self.call(self.guard, "get", f"{UNITS}flats/{self.flat.pk}/residents/"), 404)

    def test_access_ends_with_the_occupancy(self):
        resident = Resident.objects.get(user=self.me)
        self.data(self.call(self.admin, "delete", f"{USERS}residents/{resident.pk}/"))
        for user in (self.me, self.relative):
            self.data(self.call(user, "get", f"{UNITS}flats/{self.flat.pk}/"), 403)

    def test_a_role_in_one_society_shows_nothing_in_another(self):
        make_member(self.me, Roles.society_admin, self.blue)
        listing = self.data(self.call(self.me, "get", f"{UNITS}flats/"))
        self.assertEqual({row["flatId"] for row in listing["data"]}, {self.flat.pk, self.blue_flat.pk})
        self.data(self.call(self.me, "get", f"{USERS}residents/?filter_key=societyId&filter_value={self.green.pk}"))
        self.assertEqual(
            self.data(self.call(self.me, "get", f"{USERS}residents/"))["totalCount"], 0
        )


class ParallelAssignmentTests(TransactionTestCase):
    serialized_rollback = True

    def test_the_same_person_is_added_once(self):
        society = make_society("RWP", "GREEN")
        admin = make_user("9100000002")
        make_member(admin, Roles.society_admin, society)
        building = Building.objects.create(society=society, name="B")
        floor = Floor.objects.create(society=society, building=building, number=1)
        flat = Flat.objects.create(society=society, building=building, floor=floor, number="1")
        results = []
        barrier = threading.Barrier(2)

        def add():
            try:
                scope = build_scope(admin)
                barrier.wait()
                request = CreateResidentRequest(flat.pk, "Person", "+919200000001", "owner")
                ResidentView().create_extract(request, scope, admin)
                results.append("added")
            except Exception as error:
                results.append(type(error).__name__)
            finally:
                connection.close()

        threads = [threading.Thread(target=add) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(results), ["Conflict", "added"])
        self.assertEqual(Occupancy.objects.count(), 1)
        self.assertEqual(Membership.objects.filter(role__code="owner").count(), 1)
