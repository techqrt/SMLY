"""Response shapes, used for the API schema."""
from rest_framework import serializers


class ChallengeData(serializers.Serializer):
    challengeId = serializers.UUIDField()
    expiresIn = serializers.IntegerField()


class UserData(serializers.Serializer):
    userId = serializers.IntegerField()
    name = serializers.CharField()
    phone = serializers.CharField(allow_null=True)
    email = serializers.EmailField(allow_null=True)


class TokenData(serializers.Serializer):
    accessToken = serializers.CharField()
    refreshToken = serializers.CharField()
    sessionId = serializers.UUIDField()


class LoginData(TokenData):
    user = UserData()


class MembershipData(serializers.Serializer):
    role = serializers.CharField()
    organizationId = serializers.IntegerField()
    organizationName = serializers.CharField()
    societyId = serializers.IntegerField(allow_null=True)
    societyName = serializers.CharField(allow_null=True)


class PermissionData(serializers.Serializer):
    organizationId = serializers.IntegerField()
    societyId = serializers.IntegerField(allow_null=True)
    permissions = serializers.ListField(child=serializers.CharField())


class ProfileData(UserData):
    memberships = MembershipData(many=True)


class SessionData(serializers.Serializer):
    sessionId = serializers.UUIDField()
    deviceName = serializers.CharField()
    userAgent = serializers.CharField()
    ipAddress = serializers.CharField(allow_null=True)
    createdAt = serializers.DateTimeField()
    lastUsedAt = serializers.DateTimeField()
    isCurrent = serializers.BooleanField()
