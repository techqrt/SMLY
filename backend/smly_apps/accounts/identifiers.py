import re

from django.conf import settings
from django.core.exceptions import ValidationError

INTERNATIONAL = re.compile(r"\+[0-9]{8,15}")
LOCAL = re.compile(r"[0-9]{10}")


def normalize_phone(phone: str | None) -> str | None:
    """Stores every phone as +<country><number>, so one person cannot get two accounts."""
    cleaned = re.sub(r"[\s\-()]", "", phone or "")
    if not cleaned:
        return None
    if LOCAL.fullmatch(cleaned):
        cleaned = f"{settings.DEFAULT_COUNTRY_CODE}{cleaned}"
    if not INTERNATIONAL.fullmatch(cleaned):
        raise ValidationError("Enter a 10 digit number, or + followed by the country code and number")
    # "+91 098..." would be a second account for the same phone.
    if cleaned.startswith(f"{settings.DEFAULT_COUNTRY_CODE}0"):
        raise ValidationError("Leave out the 0 at the start of the number")
    return cleaned


def normalize_email(email: str | None) -> str | None:
    return (email or "").strip().lower() or None
