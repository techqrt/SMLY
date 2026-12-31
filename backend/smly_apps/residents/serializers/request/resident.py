from rest_framework import serializers

from smly_apps.accounts.serializers.request.auth import IdentifierSerializer
from smly_apps.common.fields import SentBooleanField
from smly_apps.organizations.serializers.request.organization import PHONE_PATTERN, ChangesSerializer
from smly_apps.residents.dataclasses.request import (
    AddFamilyRequest,
    AssignFlatRequest,
    CreateResidentRequest,
    LeaveFlatRequest,
    SummaryRequest,
    TransferFlatRequest,
)

EMERGENCY_FIELDS = ("emergency_contact_name", "emergency_contact_phone")


def _id(**kwargs) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, **kwargs)


class EmergencyFields(serializers.Serializer):
    emergency_contact_name = serializers.CharField(max_length=150, required=False, allow_blank=True)
    emergency_contact_phone = serializers.RegexField(PHONE_PATTERN, required=False, allow_blank=True)


def check_lives_here(attrs: dict, relation: str | None) -> None:
    """An owner may live elsewhere, so it has to be said. Everyone else lives in the flat."""
    if relation == "owner" and "lives_here" not in attrs:
        raise serializers.ValidationError({"lives_here": "Say whether the owner lives in this flat"})
    if not attrs.setdefault("lives_here", True) and relation == "tenant":
        raise serializers.ValidationError({"lives_here": "A tenant lives in the flat"})


class AssignFlatSerializer(serializers.Serializer):
    flat_id = _id()
    relation = serializers.ChoiceField(choices=["owner", "tenant"])
    lives_here = SentBooleanField(required=False)
    start_date = serializers.DateField(required=False, default=None)

    def validate(self, attrs: dict) -> dict:
        attrs = super().validate(attrs)
        check_lives_here(attrs, attrs["relation"])
        return attrs

    def create(self, validated_data: dict) -> AssignFlatRequest:
        return AssignFlatRequest(**validated_data)


class CreateResidentSerializer(AssignFlatSerializer, IdentifierSerializer, EmergencyFields):
    name = serializers.CharField(max_length=150)

    def create(self, validated_data: dict) -> CreateResidentRequest:
        emergency = {key: validated_data.pop(key) for key in EMERGENCY_FIELDS if key in validated_data}
        return CreateResidentRequest(emergency=emergency, **validated_data)


class UpdateResidentSerializer(ChangesSerializer, EmergencyFields):
    flat_id = _id(required=False)
    lives_here = serializers.BooleanField(required=False)
    start_date = serializers.DateField(required=False)

    def validate(self, attrs: dict) -> dict:
        stay = {"lives_here", "start_date"} & set(attrs)
        if stay and "flat_id" not in attrs:
            raise serializers.ValidationError({"flat_id": "Say which flat"})
        if not set(attrs) - {"flat_id"}:
            raise serializers.ValidationError("Nothing to update")
        return attrs


class TransferFlatSerializer(serializers.Serializer):
    from_flat_id = _id()
    flat_id = _id()
    date = serializers.DateField(required=False, default=None)
    confirm = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs: dict) -> dict:
        if attrs["from_flat_id"] == attrs["flat_id"]:
            raise serializers.ValidationError({"flat_id": "Choose a different flat"})
        return attrs

    def create(self, validated_data: dict) -> TransferFlatRequest:
        return TransferFlatRequest(**validated_data)


class LeaveFlatSerializer(serializers.Serializer):
    flat_id = _id()
    date = serializers.DateField(required=False, default=None)
    confirm = serializers.BooleanField(required=False, default=False)

    def create(self, validated_data: dict) -> LeaveFlatRequest:
        return LeaveFlatRequest(**validated_data)


class AddFamilySerializer(IdentifierSerializer):
    name = serializers.CharField(max_length=150)
    flat_id = _id(required=False)
    start_date = serializers.DateField(required=False, default=None)
    can_approve_visitors = serializers.BooleanField(required=False, default=False)
    can_pay_bills = serializers.BooleanField(required=False, default=False)

    def create(self, validated_data: dict) -> AddFamilyRequest:
        return AddFamilyRequest(**validated_data)


class UpdateFamilySerializer(ChangesSerializer):
    can_approve_visitors = serializers.BooleanField(required=False)
    can_pay_bills = serializers.BooleanField(required=False)


class SummarySerializer(serializers.Serializer):
    society_id = _id(required=False)
    building_id = _id(required=False)

    def create(self, validated_data: dict) -> SummaryRequest:
        return SummaryRequest(**validated_data)
