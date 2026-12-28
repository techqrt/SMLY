import io
import os
from unittest import mock

from django.core.management import CommandError, call_command
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase

from smly_apps.access.models import Membership
from smly_apps.accounts.models import User
from smly_apps.audit.models import AuditLog
from smly_apps.organizations.models import Organization, Society
from smly_apps.testsupport.factories import make_society


class SocietyTests(TestCase):
    def test_code_is_unique_inside_an_organization_only(self):
        society = make_society("Org A", "GREEN")
        make_society("Org B", "GREEN")
        with self.assertRaises(IntegrityError), transaction.atomic():
            Society.objects.create(organization=society.organization, name="Again", code="green")

    def test_organization_with_societies_cannot_be_deleted(self):
        society = make_society("Org A", "GREEN")
        with self.assertRaises(ProtectedError):
            society.organization.delete()


class CreateRwpAdminTests(TestCase):
    def run_command(self, password: str = "Str0ng-test-pass!", **options) -> str:
        output = io.StringIO()
        options.setdefault("organization", "RWP")
        options.setdefault("phone", "9000000001")
        with mock.patch.dict(os.environ, {"RWP_ADMIN_PASSWORD": password}):
            call_command("create_rwp_admin", stdout=output, **options)
        return output.getvalue()

    def test_creates_once(self):
        self.assertIn("created", self.run_command())
        self.assertIn("already exists", self.run_command(organization="rwp"))
        self.assertEqual(
            (Organization.objects.count(), User.objects.count(), Membership.objects.count(), AuditLog.objects.count()),
            (1, 1, 1, 1),
        )

    def test_refuses_a_second_organization(self):
        self.run_command()
        with self.assertRaises(CommandError):
            self.run_command(organization="Another", phone="9000000002")
        self.assertEqual(Organization.objects.count(), 1)

    def test_weak_password_changes_nothing(self):
        with self.assertRaises(CommandError):
            self.run_command(password="123")
        self.assertFalse(Organization.objects.exists())

    def test_needs_phone_or_email(self):
        with self.assertRaises(CommandError):
            self.run_command(phone=None)

    def test_refuses_a_deactivated_user(self):
        User.objects.create_user(phone="9000000001", is_active=False)
        with self.assertRaises(CommandError):
            self.run_command()
