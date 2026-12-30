from rest_framework import serializers

from smly_apps.access.dataclasses.request import CreateRoleRequest, SetPermissionsRequest, UpdateRoleRequest


class CreateRoleSerializer(serializers.Serializer):
    code = serializers.RegexField(r"^[a-z][a-z0-9_]{1,49}$")
    name = serializers.CharField(max_length=100)
    description = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")

    def create(self, validated_data: dict) -> CreateRoleRequest:
        return CreateRoleRequest(**validated_data)


class UpdateRoleSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100, required=False)
    description = serializers.CharField(max_length=300, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)
    updated_at = serializers.DateTimeField(required=False)

    def validate(self, attrs: dict) -> dict:
        if "code" in self.initial_data:
            raise serializers.ValidationError({"code": "A role code cannot be changed"})
        if not set(attrs) - {"updated_at"}:
            raise serializers.ValidationError("Nothing to update")
        return attrs

    def create(self, validated_data: dict) -> UpdateRoleRequest:
        return UpdateRoleRequest(changes=validated_data)


class SetPermissionsSerializer(serializers.Serializer):
    """The full set the role should have. An empty list removes everything."""

    permissions = serializers.ListField(child=serializers.CharField(max_length=80), max_length=500)
    confirm = serializers.BooleanField(required=False, default=False)
    updated_at = serializers.DateTimeField(required=False)

    def create(self, validated_data: dict) -> SetPermissionsRequest:
        return SetPermissionsRequest(
            codes=sorted(set(validated_data["permissions"])),
            confirm=validated_data["confirm"],
            updated_at=validated_data.get("updated_at"),
        )
