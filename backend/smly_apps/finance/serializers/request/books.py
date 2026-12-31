from rest_framework import serializers

from smly_apps.finance.dataclasses.request import (
    AttachmentRequest,
    CreateCategoryRequest,
    CreateExpenseRequest,
    CreateIncomeRequest,
    ReasonRequest,
    ReportRequest,
)
from smly_apps.finance.models import Method
from smly_apps.finance.serializers.request.finance import MoneyField
from smly_apps.organizations.serializers.request.organization import ChangesSerializer
from smly_apps.units.labels import LabelField


def _id(**kwargs) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, **kwargs)


def _date() -> serializers.DateField:
    return serializers.DateField(required=False, default=None)


def _text(length: int = 300, **kwargs) -> serializers.CharField:
    return serializers.CharField(max_length=length, **kwargs)


def _optional(length: int = 150) -> serializers.CharField:
    return _text(length, required=False, allow_blank=True, default="")


def _fixed(serializer: serializers.Serializer, fields: tuple) -> None:
    sent = [field for field in fields if field in serializer.initial_data]
    if sent:
        raise serializers.ValidationError({field: "This cannot be changed here" for field in sent})


class CreateIncomeSerializer(serializers.Serializer):
    fund_id = _id()
    amount = MoneyField()
    source = _text(150)
    method = serializers.ChoiceField(choices=Method.values)
    received_on = _date()
    received_from = _optional()
    reference = _optional(100)
    notes = _optional(300)
    confirm = serializers.BooleanField(required=False, default=False)

    def create(self, validated_data: dict) -> CreateIncomeRequest:
        return CreateIncomeRequest(**validated_data)


class UpdateIncomeSerializer(ChangesSerializer):
    fund_id = _id(required=False)
    amount = MoneyField(required=False)
    source = _text(150, required=False)
    method = serializers.ChoiceField(choices=Method.values, required=False)
    received_on = serializers.DateField(required=False)
    received_from = _text(150, required=False, allow_blank=True)
    reference = _text(100, required=False, allow_blank=True)
    notes = _text(required=False, allow_blank=True)


class CreateExpenseCategorySerializer(serializers.Serializer):
    society_id = _id()
    name = LabelField(max_length=100)
    description = _optional(300)

    def create(self, validated_data: dict) -> CreateCategoryRequest:
        return CreateCategoryRequest(**validated_data)


class UpdateExpenseCategorySerializer(ChangesSerializer):
    name = LabelField(max_length=100, required=False)
    description = _text(required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs: dict) -> dict:
        _fixed(self, ("society_id",))
        return super().validate(attrs)


class CreateExpenseSerializer(serializers.Serializer):
    category_id = _id()
    fund_id = _id()
    amount = MoneyField()
    description = _text(500)
    expense_date = _date()
    vendor = _optional()
    place = _optional()
    method = serializers.ChoiceField(choices=Method.values, default=Method.OTHER)
    reference = _optional(100)
    confirm = serializers.BooleanField(required=False, default=False)

    def create(self, validated_data: dict) -> CreateExpenseRequest:
        return CreateExpenseRequest(**validated_data)


class UpdateExpenseSerializer(ChangesSerializer):
    category_id = _id(required=False)
    fund_id = _id(required=False)
    amount = MoneyField(required=False)
    description = _text(500, required=False)
    expense_date = serializers.DateField(required=False)
    vendor = _text(150, required=False, allow_blank=True)
    place = _text(150, required=False, allow_blank=True)
    method = serializers.ChoiceField(choices=Method.values, required=False)
    reference = _text(100, required=False, allow_blank=True)

    def validate(self, attrs: dict) -> dict:
        _fixed(self, ("status",))
        return super().validate(attrs)


class FinanceReasonSerializer(serializers.Serializer):
    reason = _text()

    def create(self, validated_data: dict) -> ReasonRequest:
        return ReasonRequest(**validated_data)


class AttachmentSerializer(serializers.Serializer):
    file = serializers.FileField()

    def create(self, validated_data: dict) -> AttachmentRequest:
        return AttachmentRequest(**validated_data)


class ReportSerializer(serializers.Serializer):
    society_id = _id(required=False, default=None)
    from_date = _date()
    to_date = _date()
    as_of = _date()

    def validate(self, attrs: dict) -> dict:
        start, end = attrs.get("from_date"), attrs.get("to_date")
        if start and end and start > end:
            raise serializers.ValidationError({"from_date": "from_date cannot be after to_date"})
        return attrs

    def create(self, validated_data: dict) -> ReportRequest:
        return ReportRequest(**validated_data)
