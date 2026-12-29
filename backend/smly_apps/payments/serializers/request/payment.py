from rest_framework import serializers

from smly_apps.finance.serializers.request.finance import MoneyField
from smly_apps.payments.dataclasses.request import (
    AccountRequest,
    InitiateRequest,
    ReconcileRunRequest,
    RefundRequest,
    SocietyQueryRequest,
    VerifyRequest,
)

GATEWAY_ID = r"^[A-Za-z0-9_]+$"


def _id() -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1)


def _secret() -> serializers.CharField:
    """Blank keeps the stored secret."""
    return serializers.CharField(
        min_length=8, max_length=200, required=False, allow_blank=True, default="", write_only=True
    )


class AccountSerializer(serializers.Serializer):
    society_id = _id()
    key_id = serializers.RegexField(GATEWAY_ID, max_length=60)
    key_secret = _secret()
    webhook_secret = _secret()
    is_active = serializers.BooleanField(default=True)

    def create(self, validated_data: dict) -> AccountRequest:
        return AccountRequest(**validated_data)


class SocietyQuerySerializer(serializers.Serializer):
    society_id = _id()

    def create(self, validated_data: dict) -> SocietyQueryRequest:
        return SocietyQueryRequest(**validated_data)


class InitiateSerializer(serializers.Serializer):
    bill_id = _id()

    def validate(self, attrs: dict) -> dict:
        if "amount" in self.initial_data:
            raise serializers.ValidationError({"amount": "Online payment is for the full amount due"})
        return attrs

    def create(self, validated_data: dict) -> InitiateRequest:
        return InitiateRequest(**validated_data)


class VerifySerializer(serializers.Serializer):
    transaction_id = _id()
    razorpay_payment_id = serializers.RegexField(GATEWAY_ID, max_length=60)
    razorpay_signature = serializers.RegexField(r"^[0-9a-f]{64}$")

    def create(self, validated_data: dict) -> VerifyRequest:
        return VerifyRequest(**validated_data)


class RefundSerializer(serializers.Serializer):
    transaction_id = _id()
    reason = serializers.CharField(max_length=300)
    amount = MoneyField(required=False, default=None)

    def create(self, validated_data: dict) -> RefundRequest:
        return RefundRequest(**validated_data)


class ReconcileRunSerializer(serializers.Serializer):
    society_id = _id()
    year = serializers.IntegerField(min_value=2000, max_value=2100)
    month = serializers.IntegerField(min_value=1, max_value=12)

    def create(self, validated_data: dict) -> ReconcileRunRequest:
        return ReconcileRunRequest(**validated_data)
