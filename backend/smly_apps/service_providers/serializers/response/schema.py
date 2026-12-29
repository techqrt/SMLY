"""Response shapes, used for the API schema."""
from rest_framework import serializers


def _int(**kwargs):
    return serializers.IntegerField(**kwargs)


def _text(**kwargs):
    return serializers.CharField(allow_blank=True, **kwargs)


class ServiceCategoryData(serializers.Serializer):
    categoryId = _int()
    societyId = _int()
    name = _text()
    isActive = serializers.BooleanField()


class ProviderData(serializers.Serializer):
    providerId = _int()
    societyId = _int()
    businessName = _text()
    contactPerson = _text()
    phone = _text()
    email = _text()
    address = _text()
    serviceArea = _text()
    isActive = serializers.BooleanField()


class ProviderServiceData(serializers.Serializer):
    serviceId = _int()
    providerId = _int()
    categoryId = _int()
    categoryName = _text()
    name = _text()
    description = _text()
    price = _text(allow_null=True)
    priceUnit = _text()
    isActive = serializers.BooleanField()
