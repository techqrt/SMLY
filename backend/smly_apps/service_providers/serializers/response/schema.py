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
    averageRating = _text(allow_null=True)
    reviewCount = _int()
    hiddenReviewCount = _int()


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


def _time(**kwargs):
    return serializers.DateTimeField(**kwargs)


class BookingData(serializers.Serializer):
    bookingId = _int()
    societyId = _int()
    providerId = _int()
    businessName = _text()
    providerPhone = _text()
    serviceId = _int()
    serviceName = _text()
    flatId = _int(allow_null=True)
    flatNumber = _text(allow_null=True)
    buildingName = _text(allow_null=True)
    preferredAt = _time(allow_null=True)
    notes = _text()
    status = _text()
    quotedPrice = _text(allow_null=True)
    finalAmount = _text(allow_null=True)
    declineReason = _text()
    answeredAt = _time(allow_null=True)
    completedAt = _time(allow_null=True)
    paidAmount = _text(allow_null=True)
    paidOn = serializers.DateField(allow_null=True)
    paidMethod = _text()
    createdAt = _time()
    bookedBy = _text(required=False, allow_null=True)
    bookedByPhone = _text(required=False, allow_null=True)


class ReviewData(serializers.Serializer):
    reviewId = _int()
    rating = _int()
    comment = _text()
    createdAt = _time()
    bookingId = _int(required=False)
    hiddenAt = _time(required=False, allow_null=True)
    hiddenReason = _text(required=False)


class InvoiceData(serializers.Serializer):
    invoiceId = _int()
    societyId = _int()
    providerId = _int()
    businessName = _text()
    bookingId = _int(allow_null=True)
    number = _text()
    invoiceDate = serializers.DateField()
    amount = _text()
    description = _text()
    status = _text()
    expenseId = _int(allow_null=True)
    expenseStatus = _text(allow_null=True)
    createdAt = _time()
    hasFile = serializers.BooleanField()

