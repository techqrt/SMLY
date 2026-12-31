"""Response shapes, used for the API schema. Money is a string."""
from rest_framework import serializers


def _int(**kwargs):
    return serializers.IntegerField(**kwargs)


def _text(**kwargs):
    return serializers.CharField(allow_blank=True, **kwargs)


class CategoryData(serializers.Serializer):
    categoryId = _int()
    societyId = _int()
    name = _text()
    description = _text()
    isActive = serializers.BooleanField()


class ChargeData(serializers.Serializer):
    categoryId = _int()
    categoryName = _text()
    basis = _text()
    rate = _text()


class PlanData(serializers.Serializer):
    planId = _int()
    societyId = _int()
    name = _text()
    fundId = _int()
    issueDay = _int()
    dueDays = _int()
    appliesTo = _text()
    flatTypes = serializers.ListField(child=_text())
    flatIds = serializers.ListField(child=_int())
    charges = ChargeData(many=True)
    lateFeeType = _text()
    lateFeeValue = _text()
    lateFeeRepeat = _text()
    graceDays = _int()
    autoGenerate = serializers.BooleanField()
    isActive = serializers.BooleanField()


class BillData(serializers.Serializer):
    billId = _int()
    societyId = _int()
    number = _int()
    flatId = _int()
    flatNumber = _text()
    planId = _int(allow_null=True)
    fundId = _int()
    period = serializers.DateField()
    issueDate = serializers.DateField()
    dueDate = serializers.DateField()
    chargesTotal = _text()
    penaltyTotal = _text()
    adjustmentTotal = _text()
    total = _text()
    paidTotal = _text()
    amountDue = _text()
    status = _text()
    isOverdue = serializers.BooleanField()
    notes = _text()


class LineData(serializers.Serializer):
    categoryId = _int()
    description = _text()
    basis = _text()
    rate = _text()
    quantity = _text()
    amount = _text()


class PenaltyData(serializers.Serializer):
    penaltyId = _int()
    societyId = _int()
    billId = _int()
    billNumber = _int()
    amount = _text()
    appliedOn = serializers.DateField()
    removedAt = serializers.DateTimeField(allow_null=True)


class AdjustmentData(serializers.Serializer):
    adjustmentId = _int()
    societyId = _int()
    billId = _int()
    billNumber = _int()
    amount = _text()
    kind = _text()
    reason = _text()
    createdBy = _text()
    createdAt = serializers.DateTimeField()


class PaymentData(serializers.Serializer):
    paymentId = _int()
    societyId = _int()
    billId = _int()
    billNumber = _int()
    flatId = _int()
    amount = _text()
    paidOn = serializers.DateField()
    method = _text()
    reference = _text()
    receivedBy = _text(allow_null=True)
    refundedAmount = _text()
    reversedAt = serializers.DateTimeField(allow_null=True)
    reversalReason = _text()
    createdAt = serializers.DateTimeField()


class BillDetailData(BillData):
    lines = LineData(many=True)
    penalties = PenaltyData(many=True)
    adjustments = AdjustmentData(many=True)
    payments = PaymentData(many=True)


class SkippedData(serializers.Serializer):
    flatId = _int()
    flatNumber = _text()
    planId = _int()
    reason = _text()


class GenerationData(serializers.Serializer):
    month = _text()
    dryRun = serializers.BooleanField()
    created = _int()
    alreadyBilled = _int()
    cancelledEarlier = serializers.IntegerField()
    total = _text()
    skipped = SkippedData(many=True)


class PenaltyRunData(serializers.Serializer):
    billsChecked = _int()
    added = _int()
    removed = _int()


class MyDuesData(serializers.Serializer):
    totals = serializers.ListField(child=serializers.DictField())
    bills = BillData(many=True)


class MoneySummaryData(serializers.Serializer):
    rows = serializers.ListField(child=serializers.DictField())
    totals = serializers.ListField(child=serializers.DictField())


class CancelMonthData(serializers.Serializer):
    month = serializers.CharField()
    cancelled = serializers.IntegerField()
    keptWithPayments = serializers.IntegerField()
