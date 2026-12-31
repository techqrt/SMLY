"""Response shapes, used for the API schema."""
from rest_framework import serializers


def _int(**kwargs):
    return serializers.IntegerField(**kwargs)


def _text(**kwargs):
    return serializers.CharField(allow_blank=True, **kwargs)


def _time(**kwargs):
    return serializers.DateTimeField(**kwargs)


def _date(**kwargs):
    return serializers.DateField(**kwargs)


class WorkOrderData(serializers.Serializer):
    workOrderId = _int()
    overdue = serializers.BooleanField(required=False)
    societyId = _int()
    number = _int()
    title = _text()
    description = _text()
    place = _text()
    status = _text()
    startDate = _date(allow_null=True)
    dueDate = _date(allow_null=True)
    startedAt = _time(allow_null=True)
    completedAt = _time(allow_null=True)
    createdAt = _time()
    complaintId = _int(required=False, allow_null=True)
    budget = _text(required=False)
    approvedBudget = _text(required=False, allow_null=True)
    spent = _text(required=False)
    approvedBy = _text(required=False, allow_null=True)
    createdBy = _text(required=False, allow_null=True)
    assignedStaffId = _int(required=False, allow_null=True)
    assignedStaff = _text(required=False, allow_null=True)
    assignedProviderId = _int(required=False, allow_null=True)
    assignedProvider = _text(required=False, allow_null=True)


class WorkOrderEventData(serializers.Serializer):
    action = _text()
    note = _text()
    createdAt = _time()
    by = _text(allow_null=True)


class WorkOrderExpenseData(serializers.Serializer):
    expenseId = _int()
    number = _int()
    amount = _text()
    description = _text()
    expenseDate = _date()
    status = _text()
