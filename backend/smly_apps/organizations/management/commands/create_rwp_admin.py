import os
from getpass import getpass

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from smly.constants import Roles
from smly_apps.access.models import Membership, Role
from smly_apps.accounts.identifiers import normalize_email, normalize_phone
from smly_apps.accounts.models import User
from smly_apps.audit.writer import record_audit
from smly_apps.organizations.models import Organization


class Command(BaseCommand):
    help = "Creates an organization and its RWP super admin. Safe to run again."

    def add_arguments(self, parser) -> None:
        parser.add_argument("--organization", required=True)
        parser.add_argument("--phone")
        parser.add_argument("--email")
        parser.add_argument("--name", default="")

    @transaction.atomic
    def handle(self, *args, **options) -> None:
        try:
            phone = normalize_phone(options["phone"])
        except ValidationError as error:
            raise CommandError(" ".join(error.messages)) from error
        email = normalize_email(options["email"])
        if not (phone or email):
            raise CommandError("Give --phone or --email")

        organization = self._organization(options["organization"].strip())
        user = self._user(phone, email, options["name"])
        membership, created = Membership.objects.get_or_create(
            user=user,
            organization=organization,
            society=None,
            role=Role.objects.get(code=Roles.rwp_super_admin),
            is_active=True,
        )
        if created:
            record_audit(
                action="rwp_admin_created",
                entity=membership,
                organization_id=organization.pk,
                new_values={"user_id": user.pk, "role": Roles.rwp_super_admin},
            )
        self.stdout.write(self.style.SUCCESS("RWP admin created" if created else "RWP admin already exists"))

    @staticmethod
    def _organization(name: str) -> Organization:
        if not name:
            raise CommandError("The organization name is empty")
        existing = Organization.objects.first()
        if existing is None:
            return Organization.objects.create(name=name)
        if existing.name.lower() != name.lower():
            raise CommandError(f"RWP is the only organization and it already exists as '{existing.name}'")
        return existing

    def _user(self, phone: str | None, email: str | None, name: str) -> User:
        lookup = {"phone": phone} if phone else {"email": email}
        user = User.objects.filter(**lookup).first()
        if user is None:
            return User.objects.create_user(phone=phone, email=email, password=self._password(), name=name)
        if not user.is_active:
            raise CommandError("This user is deactivated")
        return user

    @staticmethod
    def _password() -> str:
        # Never a command line argument: it would stay in shell history.
        password = os.environ.get("RWP_ADMIN_PASSWORD") or getpass("Password: ")
        try:
            validate_password(password)
        except ValidationError as error:
            raise CommandError(" ".join(error.messages)) from error
        return password
