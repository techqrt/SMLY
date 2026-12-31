"""Response shapes, used for the API schema."""
from rest_framework import serializers


def _int(**kwargs):
    return serializers.IntegerField(**kwargs)


def _text(**kwargs):
    return serializers.CharField(allow_blank=True, **kwargs)


def _time(**kwargs):
    return serializers.DateTimeField(**kwargs)


class VisitDocumentData(serializers.Serializer):
    documentId = _int()
    contentType = _text()
    size = _int()


class VisitData(serializers.Serializer):
    visitId = _int()
    societyId = _int()
    flatId = _int()
    flatNumber = _text()
    buildingName = _text()
    gateId = _int(allow_null=True)
    name = _text()
    phone = _text()
    purpose = _text()
    people = _int()
    status = _text()
    invitationId = _int(allow_null=True)
    decidedAt = _time(allow_null=True)
    checkedInAt = _time(allow_null=True)
    checkedOutAt = _time(allow_null=True)
    createdAt = _time()
    hasPhoto = serializers.BooleanField()
    expired = serializers.BooleanField()
    closedAutomatically = serializers.BooleanField()
    # Staff only.
    registeredBy = _text(required=False, allow_null=True)
    decidedBy = _text(required=False, allow_null=True)
    documents = VisitDocumentData(many=True, required=False)


class VisitHistoryData(serializers.Serializer):
    events = serializers.ListField(child=serializers.DictField())


class VisitInvitationData(serializers.Serializer):
    invitationId = _int()
    societyId = _int()
    flatId = _int()
    flatNumber = _text()
    name = _text()
    phone = _text()
    validFrom = _time()
    validUntil = _time()
    singleUse = serializers.BooleanField()
    revokedAt = _time(allow_null=True)
    usedAt = _time(allow_null=True)
    createdAt = _time()
    # Only in the answer to creating it.
    code = _text(required=False)


class VisitLinkData(serializers.Serializer):
    url = _text()
    expiresIn = _int()


class VisitStatisticsData(serializers.Serializer):
    societies = serializers.ListField(child=serializers.DictField())
