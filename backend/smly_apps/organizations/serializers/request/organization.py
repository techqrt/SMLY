from rest_framework import serializers

from smly_apps.organizations.dataclasses.request import ChangesRequest
from smly_apps.organizations.settings_registry import SettingsSerializer

PHONE_PATTERN = r"^[0-9+\-() ]{6,20}$"


class ChangesSerializer(serializers.Serializer):
    def validate(self, attrs: dict) -> dict:
        # These two say how to save, not what to save.
        if not set(attrs) - {"updated_at", "confirm"}:
            raise serializers.ValidationError("Nothing to update")
        return attrs

    def create(self, validated_data: dict) -> ChangesRequest:
        return ChangesRequest(changes=validated_data)


class UpdateOrganizationSerializer(ChangesSerializer):
    updated_at = serializers.DateTimeField(required=False)
    name = serializers.CharField(max_length=150, required=False)
    address = serializers.CharField(max_length=300, required=False, allow_blank=True)
    contact_phone = serializers.RegexField(PHONE_PATTERN, required=False, allow_blank=True)
    contact_email = serializers.EmailField(required=False, allow_blank=True)


class UpdateSettingsSerializer(SettingsSerializer):
    def create(self, validated_data: dict) -> ChangesRequest:
        return ChangesRequest(changes=validated_data)
