import datetime as dt

from django.core.validators import MaxValueValidator, MinValueValidator
from django.utils import timezone
from rest_framework import serializers


class LocalDateTimeField(serializers.DateTimeField):
    """Keeps a time sent without a zone as it is, to be read in the society's timezone."""

    def enforce_timezone(self, value):
        return value if timezone.is_naive(value) else super().enforce_timezone(value)


class SentBooleanField(serializers.BooleanField):
    """A multipart form otherwise reads a missing field as false; this one stays missing."""

    default_empty_html = serializers.empty


YEARS = (dt.date(2000, 1, 1), dt.date(2100, 12, 31))
"""Outside these, adding a day or changing timezone can leave the calendar."""


def bounded_date() -> serializers.DateField:
    """An optional date filter that is safe to do arithmetic on."""
    return serializers.DateField(
        input_formats=["%Y-%m-%d"], required=False, default=None,
        validators=[MinValueValidator(YEARS[0]), MaxValueValidator(YEARS[1])],
    )
