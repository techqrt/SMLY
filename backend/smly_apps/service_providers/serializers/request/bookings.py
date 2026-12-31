from rest_framework import serializers

from smly_apps.common.fields import LocalDateTimeField
from smly_apps.finance.models import Method
from smly_apps.finance.serializers.request.finance import MoneyField
from smly_apps.service_providers.dataclasses.request import (
    AnswerRequest,
    BookingPaymentRequest,
    CompleteRequest,
    CreateBookingRequest,
    CreateInvoiceRequest,
    HideReviewRequest,
    InvoiceExpenseRequest,
    InvoiceFileRequest,
    ReviewRequest,
)


def _id(**kwargs) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, **kwargs)


def _optional(length: int) -> serializers.CharField:
    return serializers.CharField(max_length=length, required=False, allow_blank=True, default="")


def _money() -> MoneyField:
    return MoneyField(required=False, allow_null=True, default=None)


def _date() -> serializers.DateField:
    return serializers.DateField(required=False, default=None)


class CreateBookingSerializer(serializers.Serializer):
    service_id = _id()
    flat_id = _id(required=False, allow_null=True, default=None)
    preferred_at = LocalDateTimeField(required=False, default=None)
    notes = _optional(500)

    def create(self, validated_data: dict) -> CreateBookingRequest:
        return CreateBookingRequest(**validated_data)


class AcceptBookingSerializer(serializers.Serializer):
    quoted_price = _money()

    def create(self, validated_data: dict) -> AnswerRequest:
        return AnswerRequest(**validated_data)


class DeclineBookingSerializer(serializers.Serializer):
    reason = _optional(300)

    def create(self, validated_data: dict) -> AnswerRequest:
        return AnswerRequest(**validated_data)


class CompleteBookingSerializer(serializers.Serializer):
    final_amount = _money()

    def create(self, validated_data: dict) -> CompleteRequest:
        return CompleteRequest(**validated_data)


class BookingPaymentSerializer(serializers.Serializer):
    amount = MoneyField()
    method = serializers.ChoiceField(choices=Method.values)
    paid_on = _date()
    confirm = serializers.BooleanField(required=False, default=False)

    def create(self, validated_data: dict) -> BookingPaymentRequest:
        return BookingPaymentRequest(**validated_data)


class ServiceReviewSerializer(serializers.Serializer):
    rating = serializers.IntegerField(min_value=1, max_value=5)
    comment = _optional(500)

    def create(self, validated_data: dict) -> ReviewRequest:
        return ReviewRequest(**validated_data)


class HideReviewSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300)

    def create(self, validated_data: dict) -> HideReviewRequest:
        return HideReviewRequest(**validated_data)


class CreateInvoiceSerializer(serializers.Serializer):
    provider_id = _id()
    number = serializers.CharField(max_length=100)
    amount = MoneyField()
    description = serializers.CharField(max_length=500)
    invoice_date = _date()
    booking_id = _id(required=False, default=None)

    def create(self, validated_data: dict) -> CreateInvoiceRequest:
        return CreateInvoiceRequest(**validated_data)


class InvoiceExpenseSerializer(serializers.Serializer):
    category_id = _id()
    fund_id = _id()
    expense_date = _date()

    def create(self, validated_data: dict) -> InvoiceExpenseRequest:
        return InvoiceExpenseRequest(**validated_data)


class InvoiceFileSerializer(serializers.Serializer):
    file = serializers.FileField()

    def create(self, validated_data: dict) -> InvoiceFileRequest:
        return InvoiceFileRequest(**validated_data)
