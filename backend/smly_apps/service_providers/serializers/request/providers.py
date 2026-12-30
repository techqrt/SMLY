from rest_framework import serializers

from smly_apps.finance.serializers.request.finance import MoneyField
from smly_apps.organizations.serializers.request.organization import ChangesSerializer
from smly_apps.service_providers.dataclasses.request import (
    CreateCategoryRequest,
    CreateProviderRequest,
    CreateServiceRequest,
)
from smly_apps.service_providers.models import ProviderService
from smly_apps.staff.serializers.request.staff import PhoneField


def _id(**kwargs) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, **kwargs)


def _text(length: int, **kwargs) -> serializers.CharField:
    return serializers.CharField(max_length=length, **kwargs)


def _optional(length: int) -> serializers.CharField:
    return _text(length, required=False, allow_blank=True, default="")


def _fixed(serializer: serializers.Serializer, fields: tuple) -> None:
    sent = [field for field in fields if field in serializer.initial_data]
    if sent:
        raise serializers.ValidationError({field: "This cannot be changed here" for field in sent})


class CreateServiceCategorySerializer(serializers.Serializer):
    society_id = _id()
    name = _text(100)

    def create(self, validated_data: dict) -> CreateCategoryRequest:
        return CreateCategoryRequest(**validated_data)


class UpdateServiceCategorySerializer(ChangesSerializer):
    name = _text(100, required=False)
    is_active = serializers.BooleanField(required=False)


class CreateProviderSerializer(serializers.Serializer):
    society_id = _id()
    business_name = _text(150)
    contact_person = _text(150)
    phone = PhoneField()
    email = serializers.EmailField(required=False, allow_blank=True, default="")
    address = _optional(300)
    service_area = _optional(200)
    confirm = serializers.BooleanField(required=False, default=False)

    def validate(self, attrs: dict) -> dict:
        if not attrs.get("phone"):
            raise serializers.ValidationError({"phone": "A phone is needed: the provider signs in with it"})
        return attrs

    def create(self, validated_data: dict) -> CreateProviderRequest:
        return CreateProviderRequest(**validated_data)


class UpdateProviderSerializer(ChangesSerializer):
    business_name = _text(150, required=False)
    contact_person = _text(150, required=False)
    email = serializers.EmailField(required=False, allow_blank=True)
    address = _text(300, required=False, allow_blank=True)
    service_area = _text(200, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs: dict) -> dict:
        _fixed(self, ("phone", "society_id"))
        return super().validate(attrs)


class CreateServiceSerializer(serializers.Serializer):
    category_id = _id()
    name = _text(150)
    description = _optional(500)
    price = MoneyField(required=False, allow_null=True, default=None)
    price_unit = serializers.ChoiceField(
        choices=ProviderService.PriceUnit.values, required=False, default=ProviderService.PriceUnit.VISIT.value
    )

    def create(self, validated_data: dict) -> CreateServiceRequest:
        return CreateServiceRequest(**validated_data)


class UpdateServiceSerializer(ChangesSerializer):
    category_id = _id(required=False)
    name = _text(150, required=False)
    description = _text(500, required=False, allow_blank=True)
    price = MoneyField(required=False, allow_null=True)
    price_unit = serializers.ChoiceField(choices=ProviderService.PriceUnit.values, required=False)
    is_active = serializers.BooleanField(required=False)
