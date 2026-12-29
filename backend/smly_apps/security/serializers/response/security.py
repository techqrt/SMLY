"""Response shapes, used for the API schema."""
from rest_framework import serializers


def _int(**kwargs):
    return serializers.IntegerField(**kwargs)


def _text(**kwargs):
    return serializers.CharField(allow_blank=True, **kwargs)


def _time(**kwargs):
    return serializers.DateTimeField(**kwargs)


class GateData(serializers.Serializer):
    gateId = _int()
    societyId = _int()
    name = _text()
    description = _text()
    isActive = serializers.BooleanField()


class ShiftData(serializers.Serializer):
    shiftId = _int()
    societyId = _int()
    guardId = _int()
    guardName = _text()
    gateId = _int()
    gateName = _text()
    startsAt = _time()
    endsAt = _time()
    checkedInAt = _time(allow_null=True)
    checkedOutAt = _time(allow_null=True)
    status = _text()
    late = serializers.BooleanField()
    hasPhoto = serializers.BooleanField()
    correctionReason = _text()


class PhotoData(serializers.Serializer):
    photoId = _int()
    name = _text()
    contentType = _text()
    size = _int()


class IncidentData(serializers.Serializer):
    incidentId = _int()
    societyId = _int()
    number = _int()
    kind = _text()
    title = _text()
    description = _text()
    place = _text()
    gateId = _int(allow_null=True)
    occurredAt = _time()
    status = _text()
    reportedBy = _text()
    resolution = _text()
    resolvedBy = _text(allow_null=True)
    resolvedAt = _time(allow_null=True)
    photos = PhotoData(many=True)


class HandoverData(serializers.Serializer):
    handoverId = _int()
    societyId = _int()
    shiftId = _int()
    notes = _text()
    openIncidents = serializers.ListField(child=serializers.DictField())
    pendingVisitors = serializers.ListField(child=serializers.DictField())
    createdBy = _text()
    createdAt = _time()
    acknowledgedBy = _text(allow_null=True)
    acknowledgedAt = _time(allow_null=True)


class ActivityData(serializers.Serializer):
    activityId = _int()
    societyId = _int()
    userId = _int()
    userName = _text()
    action = _text()
    entity = _text()
    entityId = _text()
    createdAt = _time()


class SignedLinkData(serializers.Serializer):
    url = _text()
    expiresIn = _int()


class SecurityDashboardData(serializers.Serializer):
    societies = serializers.ListField(child=serializers.DictField())
