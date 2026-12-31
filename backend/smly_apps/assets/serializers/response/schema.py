"""Response shapes, used for the API schema."""
from rest_framework import serializers


def _int(**kwargs):
    return serializers.IntegerField(**kwargs)


def _text(**kwargs):
    return serializers.CharField(allow_blank=True, **kwargs)


def _date(**kwargs):
    return serializers.DateField(**kwargs)


class AssetCategoryData(serializers.Serializer):
    categoryId = _int()
    societyId = _int()
    name = _text()
    isActive = serializers.BooleanField()


class AssetData(serializers.Serializer):
    assetId = _int()
    societyId = _int()
    categoryId = _int()
    categoryName = _text()
    name = _text()
    place = _text()
    serialNumber = _text()
    isActive = serializers.BooleanField()
    boughtOn = _date(required=False, allow_null=True)
    cost = _text(required=False, allow_null=True)
    warrantyUntil = _date(required=False, allow_null=True)
    notes = _text(required=False)


class AssetMaintenanceData(serializers.Serializer):
    maintenanceId = _int()
    assetId = _int()
    title = _text()
    dueOn = _date()
    everyMonths = _int(allow_null=True)
    doneOn = _date(allow_null=True)
    doneBy = _text()
    note = _text()
    cost = _text(required=False, allow_null=True)
    workOrderId = _int(required=False, allow_null=True)
    cancelledAt = serializers.DateTimeField(required=False, allow_null=True)
    markedBy = _text(required=False, allow_null=True)
    isOverdue = serializers.BooleanField()


class InventoryItemData(serializers.Serializer):
    itemId = _int()
    societyId = _int()
    name = _text()
    unit = _text()
    quantity = _text()
    minimumQuantity = _text(allow_null=True)
    place = _text()
    isActive = serializers.BooleanField()
    isLow = serializers.BooleanField()


class InventoryTransactionData(serializers.Serializer):
    transactionId = _int()
    societyId = _int()
    itemId = _int()
    itemName = _text()
    unit = _text()
    direction = _text()
    quantity = _text()
    balanceAfter = _text()
    note = _text()
    assetId = _int(allow_null=True)
    recordedBy = _text()
    isAdjustment = serializers.BooleanField()
    createdAt = serializers.DateTimeField()
