"""Response shapes, used for the API schema. Money is a string."""
from rest_framework import serializers


class FundData(serializers.Serializer):
    fundId = serializers.IntegerField()
    societyId = serializers.IntegerField()
    name = serializers.CharField()
    fundType = serializers.CharField()
    description = serializers.CharField(allow_blank=True)
    balance = serializers.CharField()
    isActive = serializers.BooleanField()
    createdAt = serializers.DateTimeField()


class EntryData(serializers.Serializer):
    entryId = serializers.IntegerField()
    societyId = serializers.IntegerField()
    fundId = serializers.IntegerField()
    fundName = serializers.CharField()
    amount = serializers.CharField()
    balanceAfter = serializers.CharField()
    entryType = serializers.CharField()
    entryDate = serializers.DateField()
    description = serializers.CharField(allow_blank=True)
    transferId = serializers.IntegerField(allow_null=True)
    reversesId = serializers.IntegerField(allow_null=True)
    reversedById = serializers.IntegerField(allow_null=True)
    createdBy = serializers.CharField(allow_blank=True, allow_null=True)
    createdAt = serializers.DateTimeField()


class TransferData(serializers.Serializer):
    transferId = serializers.IntegerField()
    societyId = serializers.IntegerField()
    fromFundId = serializers.IntegerField()
    toFundId = serializers.IntegerField()
    amount = serializers.CharField()
    transferDate = serializers.DateField()
    reason = serializers.CharField()
    createdAt = serializers.DateTimeField()
    entries = EntryData(many=True)
