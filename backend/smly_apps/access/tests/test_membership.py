from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from smly.constants import Roles
from smly_apps.access.models import Role
from smly_apps.testsupport.factories import make_member, make_society, make_user


class MembershipTests(TestCase):
    def setUp(self):
        self.society = make_society("Org A", "GREEN")
        self.user = make_user("9000000009")

    def test_system_roles_are_seeded(self):
        codes = {value for key, value in vars(Roles).items() if not key.startswith("_")}
        self.assertEqual(set(Role.objects.filter(is_system=True).values_list("code", flat=True)), codes)

    def test_duplicate_active_membership_is_rejected(self):
        first = make_member(self.user, Roles.owner, self.society)
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_member(self.user, Roles.owner, self.society)
        first.deactivate()
        make_member(self.user, Roles.owner, self.society)

    def test_duplicate_organization_membership_is_rejected(self):
        organization = self.society.organization
        make_member(self.user, Roles.rwp_super_admin, organization=organization)
        with self.assertRaises(IntegrityError), transaction.atomic():
            make_member(self.user, Roles.rwp_super_admin, organization=organization)

    def test_role_level_must_match_placement(self):
        other = make_society("Org B", "BLUE")
        cases = (
            (Roles.rwp_super_admin, self.society, self.society.organization),
            (Roles.owner, None, self.society.organization),
            (Roles.owner, self.society, other.organization),
        )
        for role, society, organization in cases:
            with self.subTest(role=role), self.assertRaises(ValidationError):
                make_member(self.user, role, society, organization)
