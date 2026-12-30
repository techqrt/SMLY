"""Response shapes, used for the API schema. Money is a string."""
from rest_framework import serializers


def _int(**kwargs):
    return serializers.IntegerField(**kwargs)


def _text(**kwargs):
    return serializers.CharField(allow_blank=True, **kwargs)


class GatewayAccountData(serializers.Serializer):
    societyId = _int()
    keyId = _text()
    hasKeySecret = serializers.BooleanField()
    hasWebhookSecret = serializers.BooleanField()
    webhookPath = _text()
    isActive = serializers.BooleanField()
    lastAcceptedAt = serializers.DateTimeField(allow_null=True)
    lastRejectedAt = serializers.DateTimeField(allow_null=True)


class OrderData(serializers.Serializer):
    transactionId = _int()
    orderId = _text()
    keyId = _text()
    amount = _text()
    amountPaise = _int()
    currency = _text()


class VerifyData(serializers.Serializer):
    transactionId = _int()
    status = _text()


class MyTransactionData(serializers.Serializer):
    transactionId = _int()
    societyId = _int()
    billId = _int()
    billNumber = _int()
    amount = _text()
    orderId = _text()
    paymentId = _text()
    status = _text()
    unappliedAmount = _text()
    createdAt = serializers.DateTimeField()


class TransactionData(MyTransactionData):
    flatId = _int()
    payerName = _text()
    issue = _text()
    settlementId = _text()
    settlementUtr = _text()
    fee = _text(allow_null=True)
    tax = _text(allow_null=True)


class RefundData(serializers.Serializer):
    refundId = _int()
    societyId = _int()
    transactionId = _int()
    amount = _text()
    reason = _text()
    status = _text()
    razorpayRefundId = _text()
    requestedBy = _text()
    createdAt = serializers.DateTimeField()


class ReconcileData(serializers.Serializer):
    rechecked = _int()
    matched = _int()
    differences = serializers.ListField(child=serializers.DictField())
