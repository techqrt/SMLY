from rest_framework import serializers

from smly_apps.organizations.dataclasses.request import CreateSocietyRequest
from smly_apps.organizations.serializers.request.organization import PHONE_PATTERN, ChangesSerializer


class SocietyFields(serializers.Serializer):
    address = serializers.CharField(max_length=300, required=False, allow_blank=True)
    city = serializers.CharField(max_length=100, required=False, allow_blank=True)
    state = serializers.CharField(max_length=100, required=False, allow_blank=True)
    pincode = serializers.RegexField(r"^[0-9A-Za-z \-]{3,12}$", required=False, allow_blank=True)
    contact_phone = serializers.RegexField(PHONE_PATTERN, required=False, allow_blank=True)
    contact_email = serializers.EmailField(required=False, allow_blank=True)


class CreateSocietySerializer(SocietyFields):
    name = serializers.CharField(max_length=150)
    code = serializers.RegexField(r"^[0-9A-Za-z_\-]{1,30}$")

    def create(self, validated_data: dict) -> CreateSocietyRequest:
        return CreateSocietyRequest(fields=validated_data)


class UpdateSocietySerializer(ChangesSerializer, SocietyFields):
    name = serializers.CharField(max_length=150, required=False)
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs: dict) -> dict:
        if "code" in self.initial_data:
            raise serializers.ValidationError({"code": "A society code cannot be changed"})
        return super().validate(attrs)
