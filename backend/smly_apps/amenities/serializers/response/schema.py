"""Response shapes, used for the API schema."""
from rest_framework import serializers


def _int(**kwargs):
    return serializers.IntegerField(**kwargs)


def _text(**kwargs):
    return serializers.CharField(allow_blank=True, **kwargs)


class AmenityData(serializers.Serializer):
    amenityId = _int()
    societyId = _int()
    name = _text()
    description = _text()
    opensAt = serializers.TimeField()
    closesAt = serializers.TimeField()
    capacity = _int()
    maxMinutes = _int()
    daysAhead = _int()
    perFlatLimit = _int()
    needsApproval = serializers.BooleanField()
    fee = _text()
    isActive = serializers.BooleanField()
    fundId = _int(required=False, allow_null=True)
    categoryId = _int(required=False, allow_null=True)


class FreeTimeData(serializers.Serializer):
    startTime = _text()
    endTime = _text()


class AvailabilityData(serializers.Serializer):
    amenityId = _int()
    date = serializers.DateField()
    opensAt = serializers.TimeField()
    closesAt = serializers.TimeField()
    free = FreeTimeData(many=True)


class AmenityBookingData(serializers.Serializer):
    amenityBookingId = _int()
    societyId = _int()
    amenityId = _int()
    amenityName = _text()
    flatId = _int()
    flatNumber = _text()
    startsAt = serializers.DateTimeField()
    endsAt = serializers.DateTimeField()
    status = _text()
    reason = _text()
    fee = _text()
    billId = _int(allow_null=True)
    createdAt = serializers.DateTimeField()
    mine = serializers.BooleanField()
    bookedBy = _text(required=False)
    decidedBy = _text(required=False, allow_null=True)
