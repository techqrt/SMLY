"""Settings a society or the organization may store. A module adds its keys here."""
from zoneinfo import available_timezones

from rest_framework import serializers


class SettingsSerializer(serializers.Serializer):
    timezone = serializers.CharField(required=False, max_length=64)
    currency = serializers.RegexField(r"^[A-Z]{3}$", required=False)
    # A work order above this needs approval. Unset (null) means every work order does.
    work_approval_limit = serializers.RegexField(r"^\d{1,12}(\.\d{1,2})?$", required=False, allow_null=True)

    # Maintenance due reminders: on or off, days before the due date, then every so many days.
    due_reminders = serializers.BooleanField(required=False)
    reminder_days_before = serializers.IntegerField(required=False, min_value=0, max_value=30)
    reminder_repeat_days = serializers.IntegerField(required=False, min_value=0, max_value=60)

    # Optional features a society switches on or off. History stays when one is off.
    staff_attendance = serializers.BooleanField(required=False)
    domestic_workers = serializers.BooleanField(required=False)
    common_chat = serializers.BooleanField(required=False)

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


DEFAULT_SETTINGS = {
    "timezone": "Asia/Kolkata", "currency": "INR", "work_approval_limit": None,
    "due_reminders": True, "reminder_days_before": 3, "reminder_repeat_days": 7,
    "staff_attendance": True, "domestic_workers": False,
    "common_chat": True,
}


def effective_settings(*layers: dict) -> dict:
    """Later layers win: defaults, then the organization, then the society."""
    result = dict(DEFAULT_SETTINGS)
    for layer in layers:
        result.update({key: value for key, value in layer.items() if key in DEFAULT_SETTINGS})
    return result


def currency_of(society) -> str:
    return effective_settings(society.organization.settings, society.settings)["currency"]
