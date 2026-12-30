from smly.constants import Roles
from smly_apps.access.models import Membership, Permission, Role
from smly_apps.access.permission_registry import PERMISSIONS
from smly_apps.audit.models import AuditLog
from smly_apps.organizations.tests.base import SOCIETIES, SUPER, OrganizationTestCase

SYSTEM = "/api/v1/system/"
ROLES = f"{SYSTEM}roles/"
MINE = "/api/v1/auth/permissions/"
SETTINGS = "society_settings.manage"
UNIT = ["unit.manage", "unit.view"]
COMPLAINT = ["complaint.manage", "complaint.view"]
WORK = ["work.approve", "work.manage", "work.view"]
COMMUNITY = ["community.manage", "community.view"]
DOCUMENT = ["document.manage", "document.view"]
AMENITY = ["amenity.manage", "amenity.view"]
PARKING = ["parking.manage", "parking.view"]
ASSET = ["asset.manage", "asset.view"]
NOTIFICATION = ["notification.broadcast", "notification.emergency", "notification.manage"]
PROVIDER = ["provider.manage", "provider.view"]
RESIDENT = ["resident.manage", "resident.view"]
SECURITY = ["security.manage", "security.view"]
STAFF = ["staff.manage", "staff.view"]
VISITOR = ["visitor.manage", "visitor.view"]
USER = ["user.edit", "user.view"]
EXPENSE = ["expense.approve", "expense.create"]
FINANCE = ["finance.manage", "finance.transfer", "finance.view"]
MAINTENANCE = ["maintenance.adjust", "maintenance.collect", "maintenance.manage", "maintenance.view"]
PAYMENT = ["payment.reconcile", "payment.refund", "payment.view"]


class RoleTestCase(OrganizationTestCase):
    def role(self, code: str) -> Role:
        return Role.objects.get(code=code)

    def create_role(self, *permissions: str, code: str = "treasurer") -> int:
        data = self.data(self.call(self.rwp, "post", ROLES, {"code": code, "name": code.title()}), 201)
        self.grant(data["roleId"], *permissions)
        return data["roleId"]

    def grant(self, role_id: int, *permissions: str, expected: int = 200, **extra):
        url = f"{ROLES}{role_id}/permissions/"
        return self.data(self.call(self.rwp, "post", url, {"permissions": list(permissions), **extra}), expected)

    def assign(self, society, role_id: int, phone: str = "9100000005", expected: int = 201):
        body = {"society_id": society.pk, "name": "Person", "phone": phone, "role_id": role_id}
        return self.data(self.call(self.rwp, "post", f"{SUPER}admins/", body), expected)

    def settings_status(self, user, society) -> int:
        return self.call(user, "get", f"{SOCIETIES}{society.pk}/settings/").status_code


class AccessTests(RoleTestCase):
    def test_only_rwp_reaches_role_management(self):
        role_id = self.create_role()
        endpoints = (
            ("get", f"{SYSTEM}permissions/"), ("get", ROLES), ("post", ROLES), ("get", f"{ROLES}{role_id}/"),
            ("patch", f"{ROLES}{role_id}/"), ("delete", f"{ROLES}{role_id}/"), ("post", f"{ROLES}{role_id}/permissions/"),
        )
        for method, url in endpoints:
            for user, expected in ((None, 401), (self.admin, 403), (self.owner, 403), (self.nobody, 403)):
                with self.subTest(method=method, url=url, user=user and user.phone):
                    self.assertEqual(self.call(user, method, url, {}).status_code, expected)

    def test_custom_role_cannot_hold_role_management_so_nobody_raises_own_access(self):
        role_id = self.create_role()
        self.grant(role_id, "role.manage", expected=400)
        self.grant(self.role(Roles.society_admin).pk, "admin.manage", expected=400)


class CatalogueTests(RoleTestCase):
    def test_table_matches_the_registry(self):
        rows = {(p.code, p.name, p.module, p.level) for p in Permission.objects.all()}
        self.assertEqual(rows, {(code, *details) for code, details in PERMISSIONS.items()})
        data = self.data(self.call(self.rwp, "get", f"{SYSTEM}permissions/?limit=100"))
        self.assertEqual(data["totalCount"], len(PERMISSIONS))

    def test_roles_list_shows_permissions(self):
        rows = self.data(self.call(self.rwp, "get", f"{ROLES}?limit=50"))["data"]
        by_code = {row["code"]: row["permissions"] for row in rows}
        self.assertEqual(by_code["society_admin"], [*AMENITY, *ASSET, "attendance.manage", "audit.view", "chat.moderate", *COMMUNITY, *COMPLAINT, "directory.manage", *DOCUMENT, *EXPENSE, *FINANCE, *MAINTENANCE, "meeting.manage", *NOTIFICATION, *PARKING, *PAYMENT, *PROVIDER, "report.view", *RESIDENT, *SECURITY, "society.update_contact", SETTINGS, *STAFF, *UNIT, *USER, *VISITOR, *WORK])
        self.assertEqual(sorted(by_code["rwp_super_admin"]), sorted(PERMISSIONS))
        self.assertEqual(by_code["owner"], [])


class RoleManagementTests(RoleTestCase):
    def test_create_update_and_duplicate(self):
        role_id = self.create_role()
        role = Role.objects.get(pk=role_id)
        self.assertEqual((role.level, role.organization, role.is_system), ("society", self.organization, False))
        self.data(self.call(self.rwp, "post", ROLES, {"code": "treasurer", "name": "x"}), 409)
        data = self.data(self.call(self.rwp, "patch", f"{ROLES}{role_id}/", {"name": "Cashier"}))
        self.assertEqual(data["name"], "Cashier")
        self.data(self.call(self.rwp, "patch", f"{ROLES}{role_id}/", {"code": "other"}), 400)
        self.assertTrue(AuditLog.objects.filter(action="role_updated").exists())

    def test_invalid_input(self):
        for body in ({}, {"code": "Bad Code", "name": "x"}, {"code": "ok_code"}):
            self.data(self.call(self.rwp, "post", ROLES, body), 400)
        self.grant(self.create_role(), "no.such", expected=400)

    def test_built_in_roles_and_super_admin_are_protected(self):
        for code in (Roles.society_admin, Roles.rwp_super_admin):
            url = f"{ROLES}{self.role(code).pk}/"
            self.data(self.call(self.rwp, "patch", url, {"name": "x"}), 400)
            self.data(self.call(self.rwp, "delete", url), 400)
        self.grant(self.role(Roles.rwp_super_admin).pk, expected=400)

    def test_other_built_in_roles_keep_their_permissions(self):
        for code in (Roles.owner, Roles.tenant, Roles.family_member, Roles.guard, Roles.staff, Roles.service_provider):
            with self.subTest(code=code):
                self.grant(self.role(code).pk, SETTINGS, expected=400)
                self.grant(self.role(code).pk, expected=400)

    def test_adding_to_the_admin_role_needs_no_confirmation(self):
        role = self.role(Roles.society_admin)
        codes = self.data(self.call(self.rwp, "get", f"{ROLES}{role.pk}/"))["permissions"]
        self.grant(role.pk, *codes)

    def test_save_from_an_old_screen_is_refused(self):
        role_id = self.create_role()
        url = f"{ROLES}{role_id}/"
        seen = self.data(self.call(self.rwp, "get", url))["updatedAt"]
        after = self.grant(role_id, SETTINGS, updated_at=seen)["updatedAt"]
        self.assertNotEqual(after, seen)
        self.grant(role_id, expected=409, updated_at=seen)
        self.data(self.call(self.rwp, "patch", url, {"name": "Old", "updated_at": seen}), 409)
        self.data(self.call(self.rwp, "patch", url, {"updated_at": after}), 400)
        self.data(self.call(self.rwp, "patch", url, {"name": "New", "updated_at": after}))
        self.assertEqual(self.data(self.call(self.rwp, "get", url))["permissions"], [SETTINGS])

    def test_role_of_another_organization_is_404(self):
        foreign = Role.objects.create(
            code="foreign", name="Foreign", level="society", organization=self.other.organization
        )
        self.data(self.call(self.rwp, "get", f"{ROLES}{foreign.pk}/"), 404)
        self.grant(foreign.pk, expected=404)
        self.assign(self.green, foreign.pk, expected=400)

    def test_assigned_role_cannot_be_deactivated(self):
        role_id = self.create_role()
        assignment = self.assign(self.green, role_id)
        self.data(self.call(self.rwp, "delete", f"{ROLES}{role_id}/"), 409)
        self.data(self.call(self.rwp, "delete", f"{SUPER}admins/{assignment['adminId']}/"))
        self.data(self.call(self.rwp, "delete", f"{ROLES}{role_id}/"))
        self.assign(self.green, role_id, expected=400)
        self.data(self.call(self.rwp, "patch", f"{SUPER}admins/{assignment['adminId']}/", {"is_active": True}), 400)


class EffectTests(RoleTestCase):
    def test_custom_role_grants_and_loses_a_permission_in_one_society(self):
        role_id = self.create_role(SETTINGS)
        data = self.assign(self.green, role_id)
        self.assertEqual((data["role"], data["roleId"]), ("treasurer", role_id))
        self.assertEqual(self.settings_status(self.nobody, self.green), 200)
        self.assertEqual(self.settings_status(self.nobody, self.blue), 404)
        # Only what was granted: contacts stay closed.
        self.data(self.call(self.nobody, "patch", f"{SOCIETIES}{self.green.pk}/", {"city": "x"}), 403)
        self.grant(role_id)
        self.assertEqual(self.settings_status(self.nobody, self.green), 403)

    def test_permission_does_not_carry_to_a_society_with_another_role(self):
        role_id = self.create_role(SETTINGS)
        self.assign(self.blue, role_id, phone="9100000003")  # owner in GREEN
        self.assertEqual(self.settings_status(self.owner, self.blue), 200)
        self.assertEqual(self.settings_status(self.owner, self.green), 404)

    def test_built_in_admin_can_be_narrowed(self):
        role_id = self.role(Roles.society_admin).pk
        self.grant(role_id, SETTINGS, expected=409)
        self.assertEqual(self.data(self.call(self.admin, "patch", f"{SOCIETIES}{self.green.pk}/", {"city": "y"}))["city"], "y")
        self.grant(role_id, SETTINGS, confirm=True)
        self.data(self.call(self.admin, "patch", f"{SOCIETIES}{self.green.pk}/", {"city": "x"}), 403)
        self.assertEqual(self.settings_status(self.admin, self.green), 200)
        entry = AuditLog.objects.get(action="role_permissions_changed")
        self.assertEqual(entry.new_values, {"permissions": [SETTINGS]})

    def test_one_person_may_hold_two_roles_in_a_society(self):
        role_id = self.create_role(SETTINGS)
        self.assign(self.green, role_id, phone="9100000002")
        self.assign(self.green, role_id, phone="9100000002", expected=409)
        rows = self.data(self.call(self.rwp, "get", f"{SUPER}admins/?filter_key=roleId&filter_value={role_id}"))
        self.assertEqual([row["role"] for row in rows["data"]], ["treasurer"])

    def test_resident_roles_cannot_be_given_through_admins(self):
        for code in (Roles.owner, Roles.guard, Roles.rwp_super_admin):
            self.assign(self.green, self.role(code).pk, expected=400)
        self.assertEqual(Membership.objects.filter(user=self.nobody).count(), 0)


class MyPermissionTests(RoleTestCase):
    def test_each_caller_sees_own_permissions(self):
        admin = self.data(self.call(self.admin, "get", MINE))
        self.assertEqual(
            [(p["societyId"], p["permissions"]) for p in admin],
            [(self.green.pk, [*AMENITY, *ASSET, "attendance.manage", "audit.view", "chat.moderate", *COMMUNITY, *COMPLAINT, "directory.manage", *DOCUMENT, *EXPENSE, *FINANCE, *MAINTENANCE, "meeting.manage", *NOTIFICATION, *PARKING, *PAYMENT, *PROVIDER, "report.view", *RESIDENT, *SECURITY, "society.update_contact", SETTINGS, *STAFF, *UNIT, *USER, *VISITOR, *WORK])],
        )
        rwp = self.data(self.call(self.rwp, "get", MINE))
        self.assertEqual((rwp[0]["societyId"], rwp[0]["permissions"]), (None, sorted(PERMISSIONS)))
        self.assertEqual(self.data(self.call(self.nobody, "get", MINE)), [])
        self.data(self.call(None, "get", MINE), 401)
