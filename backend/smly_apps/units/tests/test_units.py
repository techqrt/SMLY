import threading

from django.db import connection
from django.test import TransactionTestCase

from smly.constants import Roles
from smly_apps.access.models import Permission, Role, RolePermission
from smly_apps.audit.models import AuditLog
from smly_apps.common.tenancy import build_scope
from smly_apps.testsupport.factories import make_member, make_society, make_user
from smly_apps.units.models import Building, Flat, Floor, Wing
from smly_apps.units.tests.base import UNITS, UnitTestCase
from smly_apps.units.views.unit import BUILDING, UnitView


class AccessTests(UnitTestCase):
    def lists(self):
        return ["buildings/", "wings/", "floors/", "flats/"]

    def test_who_may_read(self):
        for path in self.lists():
            with self.subTest(path=path):
                for user in (self.rwp, self.admin, self.guard):
                    self.get(path, user)
                for user in (self.owner, self.nobody):
                    self.get(path, user, expected=403)
                self.get(path, expected=200)
                self.assertEqual(self.call(None, "get", UNITS + path).status_code, 401)

    def test_guard_and_owner_cannot_write(self):
        for user in (self.guard, self.owner, self.nobody):
            self.post("buildings/", {"society_id": self.green.pk, "name": "New"}, user, 403)
            self.patch(f"flats/{self.flat.pk}/", {"number": "102"}, user, 403)
            self.delete(f"flats/{self.flat.pk}/", user, 403)

    def test_rwp_can_write_in_any_society(self):
        self.post("buildings/", {"society_id": self.blue.pk, "name": "New"}, self.rwp)

    def test_custom_role_gets_only_what_it_is_granted(self):
        role = Role.objects.create(
            code="clerk", name="Clerk", level=Role.Level.SOCIETY, organization=self.organization
        )
        RolePermission.objects.create(role=role, permission=Permission.objects.get(code="unit.view"))
        clerk = make_user("9100000007")
        make_member(clerk, "clerk", self.green)
        self.get("flats/", clerk)
        self.post("buildings/", {"society_id": self.green.pk, "name": "New"}, clerk, 403)

    def test_lists_and_objects_stay_inside_the_society(self):
        self.assertEqual([row["flatId"] for row in self.get("flats/")["data"]], [self.flat.pk])
        self.assertEqual(self.get(f"flats/?filter_key=societyId&filter_value={self.blue.pk}")["totalCount"], 0)
        self.assertEqual(self.get("flats/", self.rwp)["totalCount"], 2)
        for path in (f"buildings/{self.block.pk}/", f"floors/{self.blue_floor.pk}/", f"flats/{self.blue_flat.pk}/"):
            with self.subTest(path=path):
                self.get(path, expected=404)
                self.patch(path, {"is_active": False}, expected=404)
                self.delete(path, expected=404)

    def test_ids_of_another_society_cannot_be_used_as_parents(self):
        self.post("buildings/", {"society_id": self.blue.pk, "name": "New"}, expected=404)
        self.post("wings/", {"building_id": self.block.pk, "name": "A"}, expected=404)
        self.post("floors/", {"building_id": self.block.pk, "number": 2}, expected=404)
        self.post("floors/", {"building_id": self.tower.pk, "wing_id": 999999, "number": 2}, expected=404)
        self.post("flats/", {"floor_id": self.blue_floor.pk, "number": "201"}, expected=404)

    def test_selected_society_header_narrows_the_scope(self):
        header = {"HTTP_X_SOCIETY_ID": str(self.green.pk)}
        self.post("buildings/", {"society_id": self.blue.pk, "name": "New"}, self.rwp, 404, **header)


class RecordTests(UnitTestCase):
    def test_build_a_structure(self):
        building = self.post("buildings/", {"society_id": self.green.pk, "name": " Court "})
        self.assertEqual((building["name"], building["societyId"]), ("Court", self.green.pk))
        floor = self.post("floors/", {"building_id": building["buildingId"], "number": -1})
        flat = self.post("flats/", {"floor_id": floor["floorId"], "number": "B-1", "area_sqft": "650.50"})
        self.assertEqual(
            (flat["buildingName"], flat["wingId"], flat["floorNumber"], flat["areaSqft"]), ("Court", None, -1, 650.5)
        )
        self.assertEqual(Flat.objects.get(pk=flat["flatId"]).organization_id, self.organization.pk)

    def test_numbers_and_names_are_unique_ignoring_case(self):
        self.post("buildings/", {"society_id": self.green.pk, "name": "tower"}, expected=409)
        self.post("wings/", {"building_id": self.tower.pk, "name": "a"}, expected=409)
        self.post("floors/", {"building_id": self.tower.pk, "wing_id": self.wing.pk, "number": 1}, expected=409)
        self.post("flats/", {"floor_id": self.floor.pk, "number": "101"}, expected=409)
        self.post("flats/", {"floor_id": self.blue_floor.pk, "number": "101"}, self.blue_admin, 409)
        wing_b = self.post("wings/", {"building_id": self.tower.pk, "name": "B"})
        floor = self.post(
            "floors/", {"building_id": self.tower.pk, "wing_id": wing_b["wingId"], "number": 1}
        )
        self.post("flats/", {"floor_id": floor["floorId"], "number": "101"})

    def test_a_building_has_wings_or_floors_never_both(self):
        self.post("floors/", {"building_id": self.tower.pk, "number": 2}, expected=409)
        self.post("wings/", {"building_id": self.block.pk, "name": "A"}, self.blue_admin, 409)

    def test_wing_must_belong_to_the_building(self):
        other = Building.objects.create(society=self.green, name="Other")
        self.post("floors/", {"building_id": other.pk, "wing_id": self.wing.pk, "number": 2}, expected=400)

    def test_bad_input(self):
        self.post("floors/", {"building_id": self.tower.pk, "number": 500}, expected=400)
        self.post("flats/", {"floor_id": self.floor.pk, "number": "102", "area_sqft": "-5"}, expected=400)
        self.patch(f"flats/{self.flat.pk}/", {}, expected=400)
        self.patch(f"flats/{self.flat.pk}/", {"floor_id": self.floor.pk}, expected=400)
        self.patch(f"buildings/{self.tower.pk}/", {"society_id": self.blue.pk}, expected=400)

    def test_search_filter_and_sort(self):
        Flat.objects.create(
            society=self.green, building=self.tower, wing=self.wing, floor=self.floor, number="102"
        )
        rows = self.get("flats/?sort_by=number&sort_order=desc")["data"]
        self.assertEqual([row["number"] for row in rows], ["102", "101"])
        self.assertEqual(self.get("flats/?search_key=02")["totalCount"], 1)
        self.assertEqual(self.get(f"flats/?filter_key=floorId&filter_value={self.floor.pk}")["totalCount"], 2)

    def test_deactivate_from_the_bottom_up_and_reactivate_from_the_top(self):
        self.delete(f"buildings/{self.tower.pk}/", expected=409)
        self.delete(f"wings/{self.wing.pk}/", expected=409)
        self.patch(f"floors/{self.floor.pk}/", {"is_active": False}, expected=409)
        for path in (f"flats/{self.flat.pk}/", f"floors/{self.floor.pk}/", f"wings/{self.wing.pk}/"):
            self.delete(path)
        self.delete(f"buildings/{self.tower.pk}/")
        self.delete(f"buildings/{self.tower.pk}/")
        self.patch(f"flats/{self.flat.pk}/", {"is_active": True}, expected=409)
        self.post("flats/", {"floor_id": self.floor.pk, "number": "102"}, expected=409)
        self.post("wings/", {"building_id": self.tower.pk, "name": "B"}, expected=409)
        for path in (
            f"buildings/{self.tower.pk}/",
            f"wings/{self.wing.pk}/",
            f"floors/{self.floor.pk}/",
            f"flats/{self.flat.pk}/",
        ):
            self.patch(path, {"is_active": True})

    def test_a_deactivated_flat_keeps_its_number(self):
        self.delete(f"flats/{self.flat.pk}/")
        self.post("flats/", {"floor_id": self.floor.pk, "number": "101"}, expected=409)

    def test_reactivating_cannot_break_the_wing_rule(self):
        self.delete(f"flats/{self.flat.pk}/")
        self.delete(f"floors/{self.floor.pk}/")
        self.delete(f"wings/{self.wing.pk}/")
        self.post("floors/", {"building_id": self.tower.pk, "number": 1})
        self.patch(f"wings/{self.wing.pk}/", {"is_active": True}, expected=409)

    def test_changes_are_audited(self):
        self.patch(f"flats/{self.flat.pk}/", {"area_sqft": "700.00"})
        entry = AuditLog.objects.get(action="flat_updated")
        self.assertEqual((entry.society_id, entry.new_values), (self.green.pk, {"area_sqft": "700.00"}))
        self.delete(f"flats/{self.flat.pk}/")
        self.assertTrue(AuditLog.objects.filter(action="flat_deactivated").exists())


class ParallelCreateTests(TransactionTestCase):
    """Two requests at once must not both succeed."""

    serialized_rollback = True

    def test_one_of_two_equal_buildings_is_refused(self):
        society = make_society("RWP", "GREEN")
        admin = make_user("9100000002")
        make_member(admin, Roles.society_admin, society)
        results = []
        barrier = threading.Barrier(2)

        def create():
            try:
                scope = build_scope(admin)
                barrier.wait()
                UnitView(BUILDING).create_extract({"society_id": society.pk, "name": "Tower"}, scope, admin)
                results.append("created")
            except Exception as error:
                results.append(type(error).__name__)
            finally:
                connection.close()

        threads = [threading.Thread(target=create) for _ in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(sorted(results), ["IntegrityError", "created"])
        self.assertEqual(Building.objects.count(), 1)
        self.assertEqual((Wing.objects.count(), Floor.objects.count()), (0, 0))
