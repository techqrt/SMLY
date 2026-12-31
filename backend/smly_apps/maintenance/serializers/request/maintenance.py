import datetime as dt
from decimal import Decimal

from rest_framework import serializers

from smly_apps.finance.serializers.request.finance import MoneyField
from smly_apps.maintenance.dataclasses.request import (
    AdjustmentRequest,
    CancelMonthRequest,
    CreateBillRequest,
    CreateCategoryRequest,
    CreatePlanRequest,
    GenerateRequest,
    PaymentRequest,
    ReasonRequest,
    ReversePaymentRequest,
    SocietyRequest,
    SummaryRequest,
)
from smly_apps.maintenance.models import BillAdjustment, BillPayment, LateFee, MaintenancePlan, PlanCharge
from smly_apps.organizations.serializers.request.organization import ChangesSerializer
from smly_apps.units.labels import LabelField


def _id(**kwargs) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, **kwargs)


def _date() -> serializers.DateField:
    return serializers.DateField(required=False, default=None)


def _text(**kwargs) -> serializers.CharField:
    return serializers.CharField(max_length=300, **kwargs)


def _optional_text() -> serializers.CharField:
    return _text(required=False, allow_blank=True, default="")


class AmountField(serializers.DecimalField):
    """An amount given as a string; `signed` allows a minus, otherwise zero is the least."""

    def __init__(self, signed: bool = False, **kwargs) -> None:
        if not signed:
            kwargs["min_value"] = Decimal("0")
        super().__init__(max_digits=12, decimal_places=2, **kwargs)

    def to_internal_value(self, data):
        if not isinstance(data, str):
            raise serializers.ValidationError('Send the amount as a string, for example "1500.00"')
        return super().to_internal_value(data)


def _fixed(serializer: serializers.Serializer, fields: tuple) -> None:
    sent = [field for field in fields if field in serializer.initial_data]
    if sent:
        raise serializers.ValidationError({field: "This cannot be changed here" for field in sent})


class CreateCategorySerializer(serializers.Serializer):
    society_id = _id()
    name = LabelField(max_length=100)
    description = _optional_text()

    def create(self, validated_data: dict) -> CreateCategoryRequest:
        return CreateCategoryRequest(**validated_data)


class UpdateCategorySerializer(ChangesSerializer):
    name = LabelField(max_length=100, required=False)
    description = _text(required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs: dict) -> dict:
        _fixed(self, ("society_id",))
        return super().validate(attrs)


class ChargeSerializer(serializers.Serializer):
    category_id = _id()
    basis = serializers.ChoiceField(choices=PlanCharge.Basis.values)
    rate = MoneyField(max_value=Decimal("9999999"))


class PlanFields(serializers.Serializer):
    name = LabelField(max_length=100, required=False)
    fund_id = _id(required=False)
    issue_day = serializers.IntegerField(min_value=1, max_value=28, required=False)
    due_days = serializers.IntegerField(min_value=0, max_value=90, required=False)
    applies_to = serializers.ChoiceField(choices=MaintenancePlan.AppliesTo.values, required=False)
    flat_types = serializers.ListField(
        child=serializers.CharField(max_length=50), max_length=50, required=False
    )
    flat_ids = serializers.ListField(child=_id(), max_length=10000, required=False)
    charges = ChargeSerializer(many=True, required=False)
    late_fee_type = serializers.ChoiceField(choices=LateFee.Type.values, required=False)
    late_fee_value = AmountField(required=False)
    late_fee_repeat = serializers.ChoiceField(choices=LateFee.Repeat.values, required=False)
    grace_days = serializers.IntegerField(min_value=0, max_value=90, required=False)
    auto_generate = serializers.BooleanField(required=False)

    def validate_charges(self, value: list) -> list:
        if not value or len(value) > 30:
            raise serializers.ValidationError("Give between 1 and 30 charges")
        if len({charge["category_id"] for charge in value}) != len(value):
            raise serializers.ValidationError("A category can appear once")
        return value


class CreatePlanSerializer(PlanFields):
    society_id = _id()

    def validate(self, attrs: dict) -> dict:
        missing = [field for field in ("name", "fund_id", "charges") if field not in attrs]
        if missing:
            raise serializers.ValidationError({field: "This field is required." for field in missing})
        return attrs

    def create(self, validated_data: dict) -> CreatePlanRequest:
        return CreatePlanRequest(society_id=validated_data.pop("society_id"), values=validated_data)


class UpdatePlanSerializer(ChangesSerializer, PlanFields):
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs: dict) -> dict:
        _fixed(self, ("society_id",))
        return super().validate(attrs)


class BillLineSerializer(serializers.Serializer):
    category_id = _id()
    amount = MoneyField(max_value=Decimal("9999999999"))
    description = _optional_text()


class CreateBillSerializer(serializers.Serializer):
    flat_id = _id()
    fund_id = _id()
    lines = BillLineSerializer(many=True)
    period = _date()
    due_date = _date()
    notes = _optional_text()

    def validate_lines(self, value: list) -> list:
        if not value or len(value) > 30:
            raise serializers.ValidationError("Give between 1 and 30 lines")
        return value

    def create(self, validated_data: dict) -> CreateBillRequest:
        return CreateBillRequest(**validated_data)


class UpdateBillSerializer(ChangesSerializer):
    due_date = serializers.DateField(required=False)
    notes = _text(required=False, allow_blank=True)

    def validate(self, attrs: dict) -> dict:
        unknown = sorted(set(self.initial_data) - set(self.fields))
        if unknown:
            raise serializers.ValidationError(
                {field: "Amounts are changed with an adjustment" for field in unknown}
            )
        return super().validate(attrs)


class GenerateSerializer(serializers.Serializer):
    society_id = _id()
    month = serializers.RegexField(r"^\d{4}-(0[1-9]|1[0-2])$")
    plan_id = _id(required=False, default=None)
    dry_run = serializers.BooleanField(default=False)
    rebill_cancelled = serializers.BooleanField(default=False)

    def create(self, validated_data: dict) -> GenerateRequest:
        year, month = map(int, validated_data.pop("month").split("-"))
        if year < 2000:
            raise serializers.ValidationError({"month": "Give a later year"})
        return GenerateRequest(month=dt.date(year, month, 1), **validated_data)


class CancelMonthSerializer(serializers.Serializer):
    plan_id = _id()
    month = serializers.RegexField(r"^\d{4}-(0[1-9]|1[0-2])$")
    reason = _text()

    def create(self, validated_data: dict) -> CancelMonthRequest:
        year, month = map(int, validated_data.pop("month").split("-"))
        if year < 2000:
            raise serializers.ValidationError({"month": "Give a later year"})
        return CancelMonthRequest(month=dt.date(year, month, 1), **validated_data)


class SocietySerializer(serializers.Serializer):
    society_id = _id()

    def create(self, validated_data: dict) -> SocietyRequest:
        return SocietyRequest(**validated_data)


class ReasonSerializer(serializers.Serializer):
    reason = _text()

    def create(self, validated_data: dict) -> ReasonRequest:
        return ReasonRequest(**validated_data)


class AdjustmentSerializer(serializers.Serializer):
    bill_id = _id()
    amount = AmountField(signed=True)
    kind = serializers.ChoiceField(choices=BillAdjustment.Kind.values)
    reason = _text()

    def validate(self, attrs: dict) -> dict:
        amount, kind = attrs["amount"], attrs["kind"]
        if amount == 0:
            raise serializers.ValidationError({"amount": "The amount cannot be zero"})
        if kind == BillAdjustment.Kind.CHARGE and amount < 0:
            raise serializers.ValidationError({"amount": "A charge adds to the bill"})
        if kind in (BillAdjustment.Kind.DISCOUNT, BillAdjustment.Kind.LATE_FEE_WAIVER) and amount > 0:
            raise serializers.ValidationError({"amount": "Give a minus amount to take off the bill"})
        return attrs

    def create(self, validated_data: dict) -> AdjustmentRequest:
        return AdjustmentRequest(**validated_data)


class PaymentSerializer(serializers.Serializer):
    amount = MoneyField()
    # "online" is written only when Razorpay confirms a payment.
    method = serializers.ChoiceField(
        choices=[value for value in BillPayment.Method.values if value != BillPayment.Method.ONLINE]
    )
    paid_on = _date()
    reference = serializers.CharField(max_length=100, required=False, allow_blank=True, default="")
    confirm = serializers.BooleanField(required=False, default=False)

    def create(self, validated_data: dict) -> PaymentRequest:
        return PaymentRequest(**validated_data)


class ReversePaymentSerializer(serializers.Serializer):
    reason = _text()
    entry_date = _date()

    def create(self, validated_data: dict) -> ReversePaymentRequest:
        return ReversePaymentRequest(**validated_data)


class SummarySerializer(serializers.Serializer):
    society_id = _id(required=False, default=None)
    from_date = _date()
    to_date = _date()

    def validate(self, attrs: dict) -> dict:
        start, end = attrs.get("from_date"), attrs.get("to_date")
        if start and end and start > end:
            raise serializers.ValidationError({"from_date": "from_date cannot be after to_date"})
        return attrs

    def create(self, validated_data: dict) -> SummaryRequest:
        return SummaryRequest(**validated_data)
