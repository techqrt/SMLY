"""Response shapes, used for the API schema."""
from rest_framework import serializers


class PermissionItem(serializers.Serializer):
    code = serializers.CharField()
    name = serializers.CharField()
    module = serializers.CharField()
    level = serializers.CharField()


class RoleData(serializers.Serializer):
    roleId = serializers.IntegerField()
    code = serializers.CharField()
    name = serializers.CharField()
    description = serializers.CharField()
    level = serializers.CharField()
    isSystem = serializers.BooleanField()
    isActive = serializers.BooleanField()
    updatedAt = serializers.DateTimeField()
    permissions = serializers.ListField(child=serializers.CharField())
