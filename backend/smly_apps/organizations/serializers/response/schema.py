"""Response shapes, used for the API schema."""
from rest_framework import serializers


class OrganizationData(serializers.Serializer):
    organizationId = serializers.IntegerField()
    name = serializers.CharField()
    address = serializers.CharField()
    contactPhone = serializers.CharField()
    contactEmail = serializers.CharField()
    updatedAt = serializers.DateTimeField()


class SocietyData(serializers.Serializer):
    societyId = serializers.IntegerField()
    name = serializers.CharField()
    code = serializers.CharField()
    address = serializers.CharField()
    city = serializers.CharField()
    state = serializers.CharField()
    pincode = serializers.CharField()
    contactPhone = serializers.CharField()
    contactEmail = serializers.CharField()
    isActive = serializers.BooleanField()
    createdAt = serializers.DateTimeField()
    updatedAt = serializers.DateTimeField()


class AdminData(serializers.Serializer):
    adminId = serializers.IntegerField()
    userId = serializers.IntegerField()
    name = serializers.CharField()
    phone = serializers.CharField(allow_null=True)
    email = serializers.CharField(allow_null=True)
    societyId = serializers.IntegerField()
    societyName = serializers.CharField()
    roleId = serializers.IntegerField()
    role = serializers.CharField()
    isActive = serializers.BooleanField()
    createdAt = serializers.DateTimeField()


class SettingsData(serializers.Serializer):
    timezone = serializers.CharField()
    currency = serializers.CharField()
    work_approval_limit = serializers.CharField(allow_null=True)
    due_reminders = serializers.BooleanField()
    reminder_days_before = serializers.IntegerField()
    reminder_repeat_days = serializers.IntegerField()
    updatedAt = serializers.DateTimeField()
