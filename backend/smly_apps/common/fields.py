from django.utils import timezone
from rest_framework import serializers


class LocalDateTimeField(serializers.DateTimeField):
    """Keeps a time sent without a zone as it is, to be read in the society's timezone."""

    def enforce_timezone(self, value):
        return value if timezone.is_naive(value) else super().enforce_timezone(value)


class SentBooleanField(serializers.BooleanField):
    """A multipart form otherwise reads a missing field as false; this one stays missing."""

    default_empty_html = serializers.empty
