from rest_framework import serializers

from smly_apps.finance.serializers.request.finance import MoneyField
from smly_apps.organizations.serializers.request.organization import ChangesSerializer
from smly_apps.work_orders.dataclasses.request import (
    AssignRequest,
    CreateWorkOrderRequest,
    NoteRequest,
    WorkExpenseRequest,
)


def _id(**kwargs) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, **kwargs)


def _text(length: int, **kwargs) -> serializers.CharField:
    return serializers.CharField(max_length=length, **kwargs)


def _optional(length: int) -> serializers.CharField:
    return _text(length, required=False, allow_blank=True, default="")


def _date(**kwargs) -> serializers.DateField:
    return serializers.DateField(required=False, **kwargs)


class CreateWorkOrderSerializer(serializers.Serializer):
    society_id = _id()
    title = _text(150)
    description = _text(2000)
    budget = MoneyField()
    place = _optional(150)
    complaint_id = _id(required=False, default=None)
    start_date = _date(default=None)
    due_date = _date(default=None)

    def validate(self, attrs: dict) -> dict:
        start, due = attrs.get("start_date"), attrs.get("due_date")
        if start and due and due < start:
            raise serializers.ValidationError({"due_date": "This is before the start date"})
        return attrs

    def create(self, validated_data: dict) -> CreateWorkOrderRequest:
        return CreateWorkOrderRequest(**validated_data)


class UpdateWorkOrderSerializer(ChangesSerializer):
    title = _text(150, required=False)
    description = _text(2000, required=False)
    budget = MoneyField(required=False)
    place = _text(150, required=False, allow_blank=True)
    start_date = _date(allow_null=True)
    due_date = _date(allow_null=True)


class AssignWorkOrderSerializer(serializers.Serializer):
    staff_id = _id(required=False, default=None)
    provider_id = _id(required=False, default=None)
    note = _optional(300)

    def validate(self, attrs: dict) -> dict:
        if bool(attrs["staff_id"]) == bool(attrs["provider_id"]):
            raise serializers.ValidationError("Give exactly one of staff_id or provider_id")
        return attrs

    def create(self, validated_data: dict) -> AssignRequest:
        return AssignRequest(**validated_data)


class WorkOrderNoteSerializer(serializers.Serializer):
    note = _optional(500)

    def create(self, validated_data: dict) -> NoteRequest:
        return NoteRequest(**validated_data)


class WorkOrderReasonSerializer(serializers.Serializer):
    """Rejecting and sending back need a reason."""

    note = _text(500)

    def create(self, validated_data: dict) -> NoteRequest:
        return NoteRequest(**validated_data)


class WorkOrderExpenseSerializer(serializers.Serializer):
    category_id = _id()
    fund_id = _id()
    amount = MoneyField()
    description = _text(500)
    expense_date = _date(default=None)
    vendor = _optional(150)
    confirm = serializers.BooleanField(required=False, default=False)

    def create(self, validated_data: dict) -> WorkExpenseRequest:
        return WorkExpenseRequest(**validated_data)
