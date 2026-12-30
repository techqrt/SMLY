from decimal import Decimal

from rest_framework import serializers

from smly_apps.finance.dataclasses.request import (
    CreateFundRequest,
    OpeningBalanceRequest,
    ReverseRequest,
    TransferRequest,
)
from smly_apps.finance.models import Fund
from smly_apps.organizations.serializers.request.organization import ChangesSerializer
from smly_apps.units.labels import LabelField


class MoneyField(serializers.DecimalField):
    """A positive amount given as a string, so it never passes through a float."""

    def __init__(self, **kwargs) -> None:
        super().__init__(max_digits=14, decimal_places=2, min_value=Decimal("0.01"), **kwargs)

    def to_internal_value(self, data):
        if not isinstance(data, str):
            raise serializers.ValidationError('Send the amount as a string, for example "1500.00"')
        return super().to_internal_value(data)


def _id() -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1)


def _date() -> serializers.DateField:
    return serializers.DateField(required=False, default=None)


class CreateFundSerializer(serializers.Serializer):
    society_id = _id()
    name = LabelField(max_length=100)
    fund_type = serializers.ChoiceField(choices=Fund.Type.values)
    description = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")
    opening_balance = MoneyField(required=False, default=None)
    entry_date = _date()

    def create(self, validated_data: dict) -> CreateFundRequest:
        return CreateFundRequest(**validated_data)


class UpdateFundSerializer(ChangesSerializer):
    name = LabelField(max_length=100, required=False)
    fund_type = serializers.ChoiceField(choices=Fund.Type.values, required=False)
    description = serializers.CharField(max_length=300, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs: dict) -> dict:
        fixed = [field for field in ("balance", "opening_balance", "society_id") if field in self.initial_data]
        if fixed:
            raise serializers.ValidationError({field: "This cannot be changed here" for field in fixed})
        return super().validate(attrs)


class OpeningBalanceSerializer(serializers.Serializer):
    amount = MoneyField()
    entry_date = _date()
    description = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")

    def create(self, validated_data: dict) -> OpeningBalanceRequest:
        return OpeningBalanceRequest(**validated_data)


class TransferSerializer(serializers.Serializer):
    from_fund_id = _id()
    to_fund_id = _id()
    amount = MoneyField()
    reason = serializers.CharField(max_length=300)
    transfer_date = _date()

    def validate(self, attrs: dict) -> dict:
        if attrs["from_fund_id"] == attrs["to_fund_id"]:
            raise serializers.ValidationError({"to_fund_id": "Choose a different fund"})
        return attrs

    def create(self, validated_data: dict) -> TransferRequest:
        return TransferRequest(**validated_data)


class ReverseSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300)
    entry_date = _date()

    def create(self, validated_data: dict) -> ReverseRequest:
        return ReverseRequest(**validated_data)
