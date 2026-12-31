import re

from rest_framework import serializers

from smly_apps.common.plates import plate_form
from smly_apps.gate_operations.dataclasses.request import (
    CreateDeliveryRequest,
    CreateMovementRequest,
    CreateResidentVehicleRequest,
    CreateVehicleRequest,
    ReceiveRequest,
    VehiclePhotoRequest,
)
from smly_apps.gate_operations.models import Delivery, MaterialMovement, VehicleEntry
from smly_apps.staff.serializers.request.staff import PhoneField


def _id(**kwargs) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, **kwargs)


def _optional(length: int) -> serializers.CharField:
    return serializers.CharField(max_length=length, required=False, allow_blank=True, default="")


class PlateField(serializers.CharField):
    """Stored without spaces or dashes, so one number is always written one way."""

    def __init__(self, **kwargs) -> None:
        super().__init__(max_length=20, **kwargs)

    def to_internal_value(self, data) -> str:
        # A blank value never gets here, so nothing left means only punctuation was sent.
        plate = plate_form(super().to_internal_value(data))
        if not re.fullmatch(r"[A-Z0-9]{3,15}", plate):
            raise serializers.ValidationError("Letters and digits only, such as MH12AB1234")
        return plate


class CreateDeliverySerializer(serializers.Serializer):
    flat_id = _id()
    kind = serializers.ChoiceField(choices=Delivery.Kind.values)
    person = serializers.CharField(max_length=150)
    company = _optional(100)
    phone = PhoneField()
    gate_id = _id(required=False, default=None)

    def create(self, validated_data: dict) -> CreateDeliveryRequest:
        return CreateDeliveryRequest(**validated_data)


class CreateVehicleSerializer(serializers.Serializer):
    flat_id = _id()
    plate = PlateField()
    vehicle_type = serializers.ChoiceField(choices=VehicleEntry.Type.values)
    driver = _optional(150)
    visit_id = _id(required=False, default=None)
    gate_id = _id(required=False, default=None)

    def create(self, validated_data: dict) -> CreateVehicleRequest:
        return CreateVehicleRequest(**validated_data)


class CreateResidentVehicleSerializer(serializers.Serializer):
    flat_id = _id()
    plate = PlateField()
    vehicle_type = serializers.ChoiceField(choices=VehicleEntry.Type.values)

    def create(self, validated_data: dict) -> CreateResidentVehicleRequest:
        return CreateResidentVehicleRequest(**validated_data)


class CreateMovementSerializer(serializers.Serializer):
    flat_id = _id()
    direction = serializers.ChoiceField(choices=MaterialMovement.Direction.values)
    items = serializers.CharField(max_length=500)
    carrier = _optional(150)
    plate = PlateField(required=False, allow_blank=True, default="")

    def create(self, validated_data: dict) -> CreateMovementRequest:
        return CreateMovementRequest(**validated_data)


class ReceiveSerializer(serializers.Serializer):
    collected_by = _optional(150)

    def create(self, validated_data: dict) -> ReceiveRequest:
        return ReceiveRequest(**validated_data)


class VehiclePhotoSerializer(serializers.Serializer):
    file = serializers.FileField()

    def create(self, validated_data: dict) -> VehiclePhotoRequest:
        return VehiclePhotoRequest(**validated_data)
