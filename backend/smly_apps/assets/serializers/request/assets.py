from decimal import Decimal

from rest_framework import serializers

from smly_apps.assets.dataclasses.request import (
    AdjustRequest,
    CancelJobRequest,
    CreateAssetRequest,
    CreateCategoryRequest,
    CreateItemRequest,
    DoneRequest,
    ScheduleRequest,
    StockRequest,
)
from smly_apps.finance.serializers.request.finance import MoneyField
from smly_apps.organizations.serializers.request.organization import ChangesSerializer


def _id(**kwargs) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, **kwargs)


def _text(length: int, **kwargs) -> serializers.CharField:
    return serializers.CharField(max_length=length, **kwargs)


def _optional(length: int) -> serializers.CharField:
    return _text(length, required=False, allow_blank=True, default="")


def _date(**kwargs) -> serializers.DateField:
    return serializers.DateField(required=False, allow_null=True, **kwargs)


def _cost(**kwargs) -> MoneyField:
    return MoneyField(max_value=Decimal("9999999999"), required=False, allow_null=True, **kwargs)


class CreateAssetCategorySerializer(serializers.Serializer):
    society_id = _id()
    name = _text(100)

    def create(self, validated_data: dict) -> CreateCategoryRequest:
        return CreateCategoryRequest(**validated_data)


class UpdateAssetCategorySerializer(ChangesSerializer):
    name = _text(100, required=False)
    is_active = serializers.BooleanField(required=False)


class CreateAssetSerializer(serializers.Serializer):
    society_id = _id()
    category_id = _id()
    name = _text(150)
    place = _optional(150)
    serial_number = _optional(100)
    bought_on = _date(default=None)
    cost = _cost(default=None)
    warranty_until = _date(default=None)
    notes = _optional(1000)

    def create(self, validated_data: dict) -> CreateAssetRequest:
        society_id = validated_data.pop("society_id")
        return CreateAssetRequest(society_id, validated_data)


class UpdateAssetSerializer(ChangesSerializer):
    category_id = _id(required=False)
    name = _text(150, required=False)
    place = _text(150, required=False, allow_blank=True)
    serial_number = _text(100, required=False, allow_blank=True)
    bought_on = _date()
    cost = _cost()
    warranty_until = _date()
    notes = _text(1000, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)
    confirm = serializers.BooleanField(required=False)


class ScheduleMaintenanceSerializer(serializers.Serializer):
    title = _text(150)
    due_on = serializers.DateField()
    every_months = serializers.IntegerField(
        min_value=1, max_value=120, required=False, allow_null=True, default=None
    )
    note = _optional(600)
    work_order_id = _id(required=False, allow_null=True, default=None)

    def create(self, validated_data: dict) -> ScheduleRequest:
        return ScheduleRequest(**validated_data)


class MaintenanceDoneSerializer(serializers.Serializer):
    done_on = _date(default=None)
    done_by = _optional(150)
    note = _optional(600)
    cost = _cost(default=None)
    work_order_id = _id(required=False, allow_null=True, default=None)

    def create(self, validated_data: dict) -> DoneRequest:
        return DoneRequest(**validated_data)


class UpdateMaintenanceSerializer(ChangesSerializer):
    title = _text(150, required=False)
    due_on = serializers.DateField(required=False)
    every_months = serializers.IntegerField(min_value=1, max_value=120, required=False, allow_null=True)
    note = _text(600, required=False, allow_blank=True)


class CancelMaintenanceSerializer(serializers.Serializer):
    stop_series = serializers.BooleanField(required=False, default=False)

    def create(self, validated_data: dict) -> CancelJobRequest:
        return CancelJobRequest(**validated_data)


def _quantity(minimum: str = "0", **kwargs) -> serializers.DecimalField:
    return serializers.DecimalField(
        max_digits=12, decimal_places=2, min_value=Decimal(minimum), max_value=Decimal("999999999"), **kwargs
    )


class CreateInventoryItemSerializer(serializers.Serializer):
    society_id = _id()
    name = _text(150)
    unit = _text(20)
    minimum_quantity = _quantity(required=False, allow_null=True, default=None)
    place = _optional(150)

    def create(self, validated_data: dict) -> CreateItemRequest:
        society_id = validated_data.pop("society_id")
        return CreateItemRequest(society_id, validated_data)


class UpdateInventoryItemSerializer(ChangesSerializer):
    name = _text(150, required=False)
    unit = _text(20, required=False)
    minimum_quantity = _quantity(required=False, allow_null=True)
    place = _text(150, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)


class StockSerializer(serializers.Serializer):
    quantity = _quantity("0.01")
    note = _optional(300)
    asset_id = _id(required=False, allow_null=True, default=None)

    def create(self, validated_data: dict) -> StockRequest:
        return StockRequest(**validated_data)


class AdjustStockSerializer(serializers.Serializer):
    quantity = _quantity()
    """What was counted."""
    note = _text(300)

    def create(self, validated_data: dict) -> AdjustRequest:
        return AdjustRequest(**validated_data)
