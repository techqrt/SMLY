from rest_framework import serializers

from smly_apps.gate_operations.models import VehicleEntry
from smly_apps.organizations.serializers.request.organization import ChangesSerializer
from smly_apps.parking.dataclasses.request import AllocateRequest, CreateSlotRequest
from smly_apps.parking.models import ParkingSlot


def _id(**kwargs) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, **kwargs)


class CreateParkingSlotSerializer(serializers.Serializer):
    society_id = _id()
    number = serializers.CharField(max_length=20)
    slot_type = serializers.ChoiceField(choices=ParkingSlot.Type.values)
    place = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")

    def create(self, validated_data: dict) -> CreateSlotRequest:
        return CreateSlotRequest(**validated_data)


class UpdateParkingSlotSerializer(ChangesSerializer):
    number = serializers.CharField(max_length=20, required=False)
    slot_type = serializers.ChoiceField(choices=ParkingSlot.Type.values, required=False)
    place = serializers.CharField(max_length=100, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)


class CreateAllocationSerializer(serializers.Serializer):
    slot_id = _id()
    flat_id = _id()
    resident_vehicle_id = _id(required=False, allow_null=True, default=None)
    starts_on = serializers.DateField(required=False, allow_null=True, default=None)

    def create(self, validated_data: dict) -> AllocateRequest:
        return AllocateRequest(**validated_data)


class UpdateAllocationSerializer(ChangesSerializer):
    resident_vehicle_id = _id(allow_null=True)


class UpdateParkingVehicleSerializer(ChangesSerializer):
    vehicle_type = serializers.ChoiceField(choices=VehicleEntry.Type.values)
