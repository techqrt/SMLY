from django.utils import timezone
from rest_framework import serializers

from smly_apps.organizations.serializers.request.organization import ChangesSerializer
from smly_apps.security.dataclasses.request import (
    CheckInRequest,
    CreateGateRequest,
    CreateGuardRequest,
    CreateHandoverRequest,
    CreateIncidentRequest,
    CreateShiftRequest,
    DashboardRequest,
    HidePhotoRequest,
    PhotoRequest,
    ResolveRequest,
)
from smly_apps.security.models import Incident
from smly_apps.staff.serializers.request.staff import PhoneField
from smly_apps.units.labels import LabelField


class LocalDateTimeField(serializers.DateTimeField):
    """Keeps a time sent without a zone as it is, to be read in the society's timezone."""

    def enforce_timezone(self, value):
        return value if timezone.is_naive(value) else super().enforce_timezone(value)


def _id(**kwargs) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, **kwargs)


def _text(length: int, **kwargs) -> serializers.CharField:
    return serializers.CharField(max_length=length, **kwargs)


def _optional(length: int) -> serializers.CharField:
    return _text(length, required=False, allow_blank=True, default="")


class CreateGateSerializer(serializers.Serializer):
    society_id = _id()
    name = LabelField(max_length=100)
    description = _optional(300)

    def create(self, validated_data: dict) -> CreateGateRequest:
        return CreateGateRequest(**validated_data)


class UpdateGateSerializer(ChangesSerializer):
    name = LabelField(max_length=100, required=False)
    description = _text(300, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)


class CreateGuardSerializer(serializers.Serializer):
    society_id = _id()
    name = _text(150)
    phone = PhoneField()
    joined_on = serializers.DateField(required=False, default=None)

    def validate(self, attrs: dict) -> dict:
        if not attrs.get("phone"):
            raise serializers.ValidationError({"phone": "A guard needs a phone number to sign in"})
        return attrs

    def create(self, validated_data: dict) -> CreateGuardRequest:
        return CreateGuardRequest(**validated_data)


class UpdateGuardSerializer(ChangesSerializer):
    name = _text(150, required=False)
    joined_on = serializers.DateField(required=False)


class CreateShiftSerializer(serializers.Serializer):
    guard_id = _id()
    gate_id = _id()
    date = serializers.DateField()
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()
    repeat_until = serializers.DateField(required=False, default=None)

    def validate(self, attrs: dict) -> dict:
        until = attrs.get("repeat_until")
        if until and not 0 <= (until - attrs["date"]).days <= 30:
            raise serializers.ValidationError({"repeat_until": "From the first day, at most 31 days"})
        return attrs

    def create(self, validated_data: dict) -> CreateShiftRequest:
        return CreateShiftRequest(**validated_data)


class UpdateShiftSerializer(ChangesSerializer):
    guard_id = _id(required=False)
    gate_id = _id(required=False)
    date = serializers.DateField(required=False)
    start_time = serializers.TimeField(required=False)
    end_time = serializers.TimeField(required=False)
    cancelled = serializers.BooleanField(required=False)
    checked_in_at = LocalDateTimeField(required=False)
    checked_out_at = LocalDateTimeField(required=False)
    reason = _text(300, required=False)

    def validate(self, attrs: dict) -> dict:
        corrected = "checked_in_at" in attrs or "checked_out_at" in attrs
        if corrected and not attrs.get("reason"):
            raise serializers.ValidationError({"reason": "Say why the time is being corrected"})
        if not set(attrs) - {"reason"}:
            raise serializers.ValidationError("Nothing to update")
        return attrs


class CheckInSerializer(serializers.Serializer):
    photo = serializers.FileField()

    def create(self, validated_data: dict) -> CheckInRequest:
        return CheckInRequest(**validated_data)


class CreateIncidentSerializer(serializers.Serializer):
    society_id = _id()
    kind = serializers.ChoiceField(choices=Incident.Kind.values)
    title = _text(150)
    description = _text(2000)
    place = _optional(150)
    gate_id = _id(required=False, default=None)
    occurred_at = LocalDateTimeField(required=False, default=None)

    def create(self, validated_data: dict) -> CreateIncidentRequest:
        return CreateIncidentRequest(**validated_data)


class UpdateIncidentSerializer(ChangesSerializer):
    kind = serializers.ChoiceField(choices=Incident.Kind.values, required=False)
    title = _text(150, required=False)
    description = _text(2000, required=False)
    place = _text(150, required=False, allow_blank=True)
    gate_id = _id(required=False, allow_null=True)
    occurred_at = LocalDateTimeField(required=False)


class ResolveSerializer(serializers.Serializer):
    resolution = _text(1000)

    def create(self, validated_data: dict) -> ResolveRequest:
        return ResolveRequest(**validated_data)


class IncidentPhotoSerializer(serializers.Serializer):
    file = serializers.FileField()

    def create(self, validated_data: dict) -> PhotoRequest:
        return PhotoRequest(**validated_data)


class HidePhotoSerializer(serializers.Serializer):
    reason = _text(300)

    def create(self, validated_data: dict) -> HidePhotoRequest:
        return HidePhotoRequest(**validated_data)


class CreateHandoverSerializer(serializers.Serializer):
    shift_id = _id()
    notes = _text(2000)

    def create(self, validated_data: dict) -> CreateHandoverRequest:
        return CreateHandoverRequest(**validated_data)


class SecurityDashboardSerializer(serializers.Serializer):
    society_id = _id(required=False, default=None)

    def create(self, validated_data: dict) -> DashboardRequest:
        return DashboardRequest(**validated_data)
