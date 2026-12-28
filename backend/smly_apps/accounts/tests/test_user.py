from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase

from smly_apps.accounts.models import User


class UserTests(TestCase):
    def test_password_is_hashed_and_identifiers_normalized(self):
        user = User.objects.create_user(phone="90000 000-01", email=" A@Example.COM ", password="x-Secret-123")
        self.assertEqual((user.phone, user.email), ("+919000000001", "a@example.com"))
        self.assertNotEqual(user.password, "x-Secret-123")
        self.assertTrue(user.check_password("x-Secret-123"))

    def test_phone_or_email_is_required(self):
        with self.assertRaises(ValueError):
            User.objects.create_user()
        with self.assertRaises(IntegrityError), transaction.atomic():
            User.objects.create(phone=None, email=None)

    def test_identifiers_are_unique(self):
        User.objects.create_user(phone="9000000001", email="a@example.com")
        for values in ({"phone": "+91 90000 00001"}, {"email": "A@EXAMPLE.COM"}):
            with self.assertRaises(IntegrityError), transaction.atomic():
                User.objects.create_user(**values)

    def test_many_users_may_lack_a_phone(self):
        User.objects.create_user(email="a@example.com")
        User.objects.create_user(email="b@example.com", phone="")
        self.assertEqual(User.objects.filter(phone__isnull=True).count(), 2)

    def test_deactivate_keeps_the_row(self):
        user = User.objects.create_user(phone="9000000001")
        user.deactivate()
        self.assertFalse(User.objects.get(pk=user.pk).is_active)

    def test_phone_formats(self):
        self.assertEqual(User.objects.create_user(phone="+1 (415) 555-0100").phone, "+14155550100")
        for bad in ("12345", "919000000001", "+91abc", "09000000001"):
            with self.subTest(bad=bad), self.assertRaises(ValidationError):
                User.objects.create_user(phone=bad)
