"""Response shapes, used for the API schema. Money is a string."""
from rest_framework import serializers


def _int(**kwargs):
    return serializers.IntegerField(**kwargs)


def _text(**kwargs):
    return serializers.CharField(allow_blank=True, **kwargs)


class IncomeData(serializers.Serializer):
    incomeId = _int()
    societyId = _int()
    number = _int()
    fundId = _int()
    amount = _text()
    receivedOn = serializers.DateField()
    source = _text()
    receivedFrom = _text()
    method = _text()
    reference = _text()
    notes = _text()
    cancelledAt = serializers.DateTimeField(allow_null=True)
    cancelReason = _text()
    createdBy = _text()


class ExpenseCategoryData(serializers.Serializer):
    categoryId = _int()
    societyId = _int()
    name = _text()
    description = _text()
    isActive = serializers.BooleanField()


class AttachmentData(serializers.Serializer):
    fileId = _int()
    name = _text()
    contentType = _text()
    size = _int()


class ExpenseData(serializers.Serializer):
    expenseId = _int()
    societyId = _int()
    number = _int()
    categoryName = _text()
    amount = _text()
    expenseDate = serializers.DateField()
    vendor = _text()
    description = _text()
    place = _text()
    attachments = AttachmentData(many=True)
    # The rest is for staff only.
    categoryId = _int(required=False)
    fundId = _int(required=False)
    method = _text(required=False)
    reference = _text(required=False)
    status = _text(required=False)
    reason = _text(required=False)
    createdBy = _text(required=False, allow_null=True)
    decidedBy = _text(required=False, allow_null=True)
    decidedAt = serializers.DateTimeField(required=False, allow_null=True)


class LinkData(serializers.Serializer):
    url = _text()
    expiresIn = _int()


class ReportData(serializers.Serializer):
    societies = serializers.ListField(child=serializers.DictField())
