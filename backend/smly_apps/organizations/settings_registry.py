"""Settings a society or the organization may store. A module adds its keys here."""
from zoneinfo import available_timezones

from rest_framework import serializers


class SettingsSerializer(serializers.Serializer):
    timezone = serializers.CharField(required=False, max_length=64)
    currency = serializers.RegexField(r"^[A-Z]{3}$", required=False)
    # A work order above this needs approval. Unset (null) means every work order does.
    work_approval_limit = serializers.RegexField(r"^\d{1,12}(\.\d{1,2})?$", required=False, allow_null=True)

    def validate_timezone(self, value: str) -> str:
        if value not in available_timezones():
            raise serializers.ValidationError("Unknown timezone")
        return value

    def validate(self, attrs: dict) -> dict:
        unknown = sorted(set(self.initial_data) - set(self.fields))
        if unknown:
            raise serializers.ValidationError({key: "Unknown setting" for key in unknown})
        if not attrs:
            raise serializers.ValidationError("Nothing to update")
        return attrs


DEFAULT_SETTINGS = {"timezone": "Asia/Kolkata", "currency": "INR", "work_approval_limit": None}


def effective_settings(*layers: dict) -> dict:
    """Later layers win: defaults, then the organization, then the society."""
    result = dict(DEFAULT_SETTINGS)
    for layer in layers:
        result.update({key: value for key, value in layer.items() if key in DEFAULT_SETTINGS})
    return result


def currency_of(society) -> str:
    return effective_settings(society.organization.settings, society.settings)["currency"]
