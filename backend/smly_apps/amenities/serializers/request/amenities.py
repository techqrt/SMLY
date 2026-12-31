from decimal import Decimal

from rest_framework import serializers

from smly_apps.amenities.dataclasses.request import (
    AvailabilityRequest,
    BookRequest,
    CreateAmenityRequest,
    MoveRequest,
    ReasonRequest,
)
from smly_apps.organizations.serializers.request.organization import ChangesSerializer


def _id(**kwargs) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, **kwargs)


def _time(**kwargs) -> serializers.TimeField:
    return serializers.TimeField(input_formats=["%H:%M"], **kwargs)


def _date() -> serializers.DateField:
    return serializers.DateField(input_formats=["%Y-%m-%d"])


def _count(limit: int, **kwargs) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, max_value=limit, **kwargs)


class _FeeField(serializers.DecimalField):
    """An amount given as a string; "0" means no fee."""

    def __init__(self, **kwargs) -> None:
        super().__init__(
            max_digits=14, decimal_places=2, min_value=Decimal("0"), max_value=Decimal("9999999"), **kwargs
        )

    def to_internal_value(self, data):
        if not isinstance(data, str):
            raise serializers.ValidationError('Send the amount as a string, for example "500.00"')
        return super().to_internal_value(data)


class CreateAmenitySerializer(serializers.Serializer):
    society_id = _id()
    name = serializers.CharField(max_length=100)
    description = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    opens_at = _time()
    closes_at = _time()
    capacity = _count(1000, required=False, default=1)
    max_minutes = _count(1440)
    days_ahead = _count(365, required=False, default=30)
    per_flat_limit = _count(1000, required=False, default=2)
    needs_approval = serializers.BooleanField(required=False, default=True)
    fee = _FeeField(required=False, default=Decimal("0"))
    fund_id = _id(required=False, allow_null=True, default=None)
    category_id = _id(required=False, allow_null=True, default=None)

    def create(self, validated_data: dict) -> CreateAmenityRequest:
        society_id = validated_data.pop("society_id")
        return CreateAmenityRequest(society_id, validated_data)


class UpdateAmenitySerializer(ChangesSerializer):
    name = serializers.CharField(max_length=100, required=False)
    description = serializers.CharField(max_length=500, required=False, allow_blank=True)
    opens_at = _time(required=False)
    closes_at = _time(required=False)
    capacity = _count(1000, required=False)
    max_minutes = _count(1440, required=False)
    days_ahead = _count(365, required=False)
    per_flat_limit = _count(1000, required=False)
    confirm = serializers.BooleanField(required=False)
    needs_approval = serializers.BooleanField(required=False)
    fee = _FeeField(required=False)
    fund_id = _id(required=False, allow_null=True)
    category_id = _id(required=False, allow_null=True)
    is_active = serializers.BooleanField(required=False)


class AvailabilitySerializer(serializers.Serializer):
    date = _date()

    def create(self, validated_data: dict) -> AvailabilityRequest:
        return AvailabilityRequest(**validated_data)


class MoveAmenityBookingSerializer(serializers.Serializer):
    date = _date()
    start_time = _time()
    end_time = _time()

    def create(self, validated_data: dict) -> MoveRequest:
        return MoveRequest(**validated_data)


class CreateAmenityBookingSerializer(MoveAmenityBookingSerializer):
    amenity_id = _id()
    flat_id = _id()

    def create(self, validated_data: dict) -> BookRequest:
        return BookRequest(**validated_data)


class AmenityCancelSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")

    def create(self, validated_data: dict) -> ReasonRequest:
        return ReasonRequest(**validated_data)


class AmenityRejectSerializer(AmenityCancelSerializer):
    reason = serializers.CharField(max_length=300)
