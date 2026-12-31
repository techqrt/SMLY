from rest_framework import serializers

from smly_apps.accounts.dataclasses.request.users import CreateUserRequest
from smly_apps.accounts.serializers.request.auth import IdentifierSerializer
from smly_apps.organizations.serializers.request.organization import ChangesSerializer


class CreateUserSerializer(IdentifierSerializer):
    name = serializers.CharField(max_length=150)

    def create(self, validated_data: dict) -> CreateUserRequest:
        return CreateUserRequest(**validated_data)


class UpdateUserSerializer(ChangesSerializer):
    name = serializers.CharField(max_length=150, required=False)
    is_active = serializers.BooleanField(required=False)
    confirm = serializers.BooleanField(required=False)

    def validate(self, attrs: dict) -> dict:
        fixed = [field for field in ("phone", "email") if field in self.initial_data]
        if fixed:
            raise serializers.ValidationError({field: "This cannot be changed" for field in fixed})
        return super().validate(attrs)
