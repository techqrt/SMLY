from django.core.exceptions import ValidationError
from rest_framework import serializers

from smly_apps.accounts.identifiers import normalize_phone
from smly_apps.organizations.serializers.request.organization import ChangesSerializer
from smly_apps.staff.dataclasses.request import CreateStaffRequest
from smly_apps.staff.models import Staff


class PhoneField(serializers.CharField):
    """Stored in the same form as account phones, or blank."""

    def __init__(self, **kwargs) -> None:
        super().__init__(max_length=20, required=False, allow_blank=True, **kwargs)

    def to_internal_value(self, data) -> str:
        try:
            return normalize_phone(super().to_internal_value(data)) or ""
        except ValidationError as error:
            raise serializers.ValidationError(error.messages) from error


class NewStaffSerializer(serializers.Serializer):
    """For `societies/{id}/staff/`, where the society is in the path."""

    name = serializers.CharField(max_length=150)
    staff_type = serializers.ChoiceField(choices=Staff.Type.values)
    phone = PhoneField()
    joined_on = serializers.DateField(required=False, default=None)

    def validate(self, attrs: dict) -> dict:
        if attrs["staff_type"] == Staff.Type.GUARD and not attrs.get("phone"):
            raise serializers.ValidationError({"phone": "A guard needs a phone number to sign in"})
        return attrs

    def create(self, validated_data: dict) -> CreateStaffRequest:
        return CreateStaffRequest(**validated_data)


class CreateStaffSerializer(NewStaffSerializer):
    society_id = serializers.IntegerField(min_value=1)


class UpdateStaffSerializer(ChangesSerializer):
    name = serializers.CharField(max_length=150, required=False)
    staff_type = serializers.ChoiceField(choices=Staff.Type.values, required=False)
    phone = PhoneField()
    joined_on = serializers.DateField(required=False)
