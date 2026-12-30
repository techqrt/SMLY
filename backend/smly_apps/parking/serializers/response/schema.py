"""Response shapes, used for the API schema."""
from rest_framework import serializers


def _int(**kwargs):
    return serializers.IntegerField(**kwargs)


def _text(**kwargs):
    return serializers.CharField(allow_blank=True, **kwargs)


class ParkingSlotData(serializers.Serializer):
    slotId = _int()
    societyId = _int()
    number = _text()
    slotType = _text()
    place = _text()
    isActive = serializers.BooleanField()
    allocationId = _int(allow_null=True)


class ParkingAllocationData(serializers.Serializer):
    allocationId = _int()
    societyId = _int()
    slotId = _int()
    slotNumber = _text()
    slotType = _text()
    place = _text()
    flatId = _int()
    flatNumber = _text()
    residentVehicleId = _int(allow_null=True)
    plate = _text(allow_null=True)
    startsOn = serializers.DateField()
    endedAt = serializers.DateTimeField(allow_null=True)
    allocatedBy = _text(required=False)
