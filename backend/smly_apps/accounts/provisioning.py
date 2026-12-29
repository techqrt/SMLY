"""Finds the account for a phone or email, or opens one for someone being added by another."""
from rest_framework.exceptions import ValidationError

from smly_apps.accounts.models import User


def find_or_create_user(identifier: str, name: str) -> User:
    user = User.get_by_identifier(identifier)
    if user is None:
        # No password: they sign in by OTP, or set one through forgot-password.
        field = "email" if "@" in identifier else "phone"
        return User.objects.create_user(name=name, **{field: identifier})
    if not user.is_active:
        raise ValidationError("This user is deactivated")
    return user
