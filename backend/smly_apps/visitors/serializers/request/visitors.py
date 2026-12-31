from rest_framework import serializers

from smly_apps.common.fields import LocalDateTimeField
from smly_apps.organizations.serializers.request.organization import ChangesSerializer
from smly_apps.staff.serializers.request.staff import PhoneField
from smly_apps.visitors.dataclasses.request import (
    CreateInvitationRequest,
    CreateVisitRequest,
    HideRequest,
    StatisticsRequest,
    UploadRequest,
    VerifyCodeRequest,
)


def _id(**kwargs) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, **kwargs)


def _code(**kwargs) -> serializers.RegexField:
    return serializers.RegexField(r"^[0-9]{8}$", **kwargs)


class CreateVisitSerializer(serializers.Serializer):
    flat_id = _id()
    name = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")
    phone = PhoneField()
    purpose = serializers.CharField(max_length=200, required=False, allow_blank=True, default="")
    people = serializers.IntegerField(min_value=1, max_value=50, default=1)
    gate_id = _id(required=False, default=None)
    code = _code(required=False, default="")
    confirm = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs: dict) -> dict:
        if not attrs.get("name") and not attrs.get("code"):
            raise serializers.ValidationError({"name": "Give the visitor's name"})
        return attrs

    def create(self, validated_data: dict) -> CreateVisitRequest:
        return CreateVisitRequest(**validated_data)


class UpdateVisitSerializer(ChangesSerializer):
    name = serializers.CharField(max_length=150, required=False)
    phone = PhoneField()
    purpose = serializers.CharField(max_length=200, required=False, allow_blank=True)
    people = serializers.IntegerField(min_value=1, max_value=50, required=False)
    gate_id = _id(required=False, allow_null=True)
    cancelled = serializers.BooleanField(required=False)


class VerifyCodeSerializer(serializers.Serializer):
    society_id = _id()
    code = _code()

    def create(self, validated_data: dict) -> VerifyCodeRequest:
        return VerifyCodeRequest(**validated_data)


class VisitUploadSerializer(serializers.Serializer):
    file = serializers.FileField()

    def create(self, validated_data: dict) -> UploadRequest:
        return UploadRequest(**validated_data)


class CreateVisitInvitationSerializer(serializers.Serializer):
    flat_id = _id()
    name = serializers.CharField(max_length=150)
    phone = PhoneField()
    valid_from = LocalDateTimeField(required=False, default=None)
    valid_until = LocalDateTimeField()
    single_use = serializers.BooleanField(default=True)

    def create(self, validated_data: dict) -> CreateInvitationRequest:
        return CreateInvitationRequest(**validated_data)


class HideSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300)

    def create(self, validated_data: dict) -> HideRequest:
        return HideRequest(**validated_data)


class VisitStatisticsSerializer(serializers.Serializer):
    society_id = _id(required=False, default=None)
    from_date = serializers.DateField(required=False, default=None)
    to_date = serializers.DateField(required=False, default=None)

    def validate(self, attrs: dict) -> dict:
        start, end = attrs.get("from_date"), attrs.get("to_date")
        if start and end and start > end:
            raise serializers.ValidationError({"from_date": "from_date cannot be after to_date"})
        return attrs

    def create(self, validated_data: dict) -> StatisticsRequest:
        return StatisticsRequest(**validated_data)
