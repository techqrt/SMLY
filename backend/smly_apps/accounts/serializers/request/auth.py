import unicodedata

from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from rest_framework import serializers

from smly_apps.accounts.dataclasses.request.auth import (
    ChangePasswordRequest,
    IdentifierRequest,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
    UpdateProfileRequest,
    VerifyOtpRequest,
)
from smly_apps.accounts.identifiers import normalize_phone
from smly_apps.accounts.models import User


class PasswordField(serializers.CharField):
    def __init__(self, **kwargs) -> None:
        super().__init__(max_length=128, trim_whitespace=False, write_only=True, **kwargs)

    def to_internal_value(self, data) -> str:
        # Keyboards differ in how they type accents and Hindi marks; store and compare one form.
        return unicodedata.normalize("NFC", super().to_internal_value(data))


def check_password_strength(password: str, user: User | None = None) -> None:
    try:
        validate_password(password, user)
    except ValidationError as error:
        raise serializers.ValidationError({"password": error.messages}) from error


class IdentifierSerializer(serializers.Serializer):
    """Exactly one of `phone` or `email`, turned into `identifier`."""

    phone = serializers.CharField(max_length=20, required=False, allow_blank=True)
    email = serializers.EmailField(required=False, allow_blank=True)

    def validate(self, attrs: dict) -> dict:
        phone, email = attrs.pop("phone", ""), attrs.pop("email", "")
        if bool(phone) == bool(email):
            raise serializers.ValidationError("Give either phone or email")
        try:
            attrs["identifier"] = normalize_phone(phone) if phone else email.strip().lower()
        except ValidationError as error:
            raise serializers.ValidationError({"phone": error.messages}) from error
        return attrs

    def create(self, validated_data: dict) -> IdentifierRequest:
        return IdentifierRequest(**validated_data)


class RegisterSerializer(IdentifierSerializer):
    name = serializers.CharField(max_length=150)
    password = PasswordField()

    def validate(self, attrs: dict) -> dict:
        attrs = super().validate(attrs)
        check_password_strength(attrs["password"], User(name=attrs["name"]))
        return attrs

    def create(self, validated_data: dict) -> RegisterRequest:
        return RegisterRequest(**validated_data)


class LoginSerializer(IdentifierSerializer):
    password = PasswordField()
    device_name = serializers.CharField(max_length=100, required=False, default="")

    def create(self, validated_data: dict) -> LoginRequest:
        return LoginRequest(**validated_data)


class VerifyOtpSerializer(serializers.Serializer):
    challenge_id = serializers.UUIDField()
    code = serializers.RegexField(r"^[0-9]{4,10}$")
    device_name = serializers.CharField(max_length=100, required=False, default="")

    def create(self, validated_data: dict) -> VerifyOtpRequest:
        return VerifyOtpRequest(**validated_data)


class RefreshSerializer(serializers.Serializer):
    refresh_token = serializers.CharField(max_length=2000)

    def create(self, validated_data: dict) -> RefreshRequest:
        return RefreshRequest(**validated_data)


class ResetPasswordSerializer(serializers.Serializer):
    challenge_id = serializers.UUIDField()
    code = serializers.RegexField(r"^[0-9]{4,10}$")
    new_password = PasswordField()

    def validate(self, attrs: dict) -> dict:
        # Checked before the code is used up, so a weak password does not waste it.
        check_password_strength(attrs["new_password"])
        return attrs

    def create(self, validated_data: dict) -> ResetPasswordRequest:
        return ResetPasswordRequest(**validated_data)


class ChangePasswordSerializer(serializers.Serializer):
    current_password = PasswordField()
    new_password = PasswordField()

    def create(self, validated_data: dict) -> ChangePasswordRequest:
        return ChangePasswordRequest(**validated_data)


class UpdateProfileSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150)

    def create(self, validated_data: dict) -> UpdateProfileRequest:
        return UpdateProfileRequest(**validated_data)
