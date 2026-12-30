from rest_framework import serializers

from smly_apps.accounts.serializers.request.auth import IdentifierSerializer
from smly_apps.organizations.dataclasses.request import AdminStatusRequest, CreateAdminRequest


class CreateAdminSerializer(IdentifierSerializer):
    society_id = serializers.IntegerField(min_value=1)
    name = serializers.CharField(max_length=150)
    role_id = serializers.IntegerField(min_value=1, required=False)

    def create(self, validated_data: dict) -> CreateAdminRequest:
        return CreateAdminRequest(**validated_data)


class AdminStatusSerializer(serializers.Serializer):
    is_active = serializers.BooleanField()
    confirm = serializers.BooleanField(required=False, default=False)

    def create(self, validated_data: dict) -> AdminStatusRequest:
        return AdminStatusRequest(**validated_data)
