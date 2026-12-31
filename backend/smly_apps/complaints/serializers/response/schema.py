"""Response shapes, used for the API schema."""
from rest_framework import serializers


def _int(**kwargs):
    return serializers.IntegerField(**kwargs)


def _text(**kwargs):
    return serializers.CharField(allow_blank=True, **kwargs)


def _time(**kwargs):
    return serializers.DateTimeField(**kwargs)


class ComplaintCategoryData(serializers.Serializer):
    categoryId = _int()
    societyId = _int()
    name = _text()
    isActive = serializers.BooleanField()


class ComplaintFileData(serializers.Serializer):
    fileId = _int()
    contentType = _text()
    size = _int()


class ComplaintData(serializers.Serializer):
    complaintId = _int()
    isHidden = serializers.BooleanField(required=False)
    societyId = _int()
    number = _int()
    flatId = _int(allow_null=True)
    flatNumber = _text(allow_null=True)
    buildingName = _text(allow_null=True)
    categoryId = _int()
    categoryName = _text()
    title = _text()
    description = _text()
    place = _text()
    priority = _text()
    status = _text()
    completedAt = _time(allow_null=True)
    createdAt = _time()
    assigneeType = _text(allow_null=True)
    providerName = _text(allow_null=True)
    mine = serializers.BooleanField()
    rating = _int(allow_null=True)
    feedback = _text()
    files = ComplaintFileData(many=True)
    raisedBy = _text(required=False, allow_null=True)
    raisedByPhone = _text(required=False, allow_null=True)
    assignedUserId = _int(required=False, allow_null=True)
    assignedUser = _text(required=False, allow_null=True)
    assignedStaffId = _int(required=False, allow_null=True)
    assignedStaff = _text(required=False, allow_null=True)
    assignedProviderId = _int(required=False, allow_null=True)


class ComplaintEventData(serializers.Serializer):
    action = _text()
    note = _text()
    createdAt = _time()
    by = _text(required=False, allow_null=True)
