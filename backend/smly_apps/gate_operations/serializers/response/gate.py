"""Response shapes, used for the API schema."""
from rest_framework import serializers


def _int(**kwargs):
    return serializers.IntegerField(**kwargs)


def _text(**kwargs):
    return serializers.CharField(allow_blank=True, **kwargs)


def _time(**kwargs):
    return serializers.DateTimeField(**kwargs)


class _Entry(serializers.Serializer):
    societyId = _int()
    flatId = _int()
    flatNumber = _text()
    buildingName = _text()
    createdAt = _time()
    registeredBy = _text(required=False, allow_null=True)


class DeliveryData(_Entry):
    deliveryId = _int()
    gateId = _int(allow_null=True)
    kind = _text()
    company = _text()
    person = _text()
    phone = _text()
    status = _text()
    decidedAt = _time(allow_null=True)
    decidedBy = _text(required=False, allow_null=True)
    checkedInAt = _time(allow_null=True)
    checkedOutAt = _time(allow_null=True)
    leftAtGateAt = _time(allow_null=True)
    receivedAt = _time(allow_null=True)
    collectedBy = _text()
    confirmedBy = _text(required=False, allow_null=True)
    closedAutomatically = serializers.BooleanField()
    expired = serializers.BooleanField()


class VehicleData(_Entry):
    vehicleId = _int()
    gateId = _int(allow_null=True)
    visitId = _int(allow_null=True)
    plate = _text()
    vehicleType = _text()
    driver = _text()
    status = _text()
    decidedAt = _time(allow_null=True)
    decidedBy = _text(required=False, allow_null=True)
    residentVehicleId = _int(allow_null=True)
    checkedInAt = _time(allow_null=True)
    checkedOutAt = _time(allow_null=True)
    hasPhoto = serializers.BooleanField()
    expired = serializers.BooleanField()


class ResidentVehicleData(serializers.Serializer):
    residentVehicleId = _int()
    societyId = _int()
    flatId = _int()
    flatNumber = _text()
    buildingName = _text()
    createdAt = _time()
    plate = _text()
    vehicleType = _text()
    addedBy = _text(required=False, allow_null=True)


class MovementData(_Entry):
    movementId = _int()
    direction = _text()
    items = _text()
    carrier = _text()
    plate = _text()
    status = _text()
    decidedAt = _time(allow_null=True)
    decidedBy = _text(required=False, allow_null=True)
    expired = serializers.BooleanField()
    movedAt = _time(allow_null=True)
    movedBy = _text(required=False, allow_null=True)
