from rest_framework import serializers

from smly_apps.common.pagination import get_all_serializer
from smly_apps.notifications.email import PORTS
from smly_apps.notifications.models import Broadcast, Category, Channel
from smly_apps.notifications.templates import PLACEHOLDERS, unknown
from smly_apps.organizations.serializers.request.organization import ChangesSerializer

SORT = {"createdAt": "created_at"}
FILTERS = {"category": "category__iexact", "societyId": "society_id__exact"}
NotificationList = get_all_serializer("NotificationListSerializer", SORT, FILTERS)
BROADCAST_FILTERS = {"societyId": "society_id__exact"}
BroadcastList = get_all_serializer("BroadcastListSerializer", SORT, BROADCAST_FILTERS)


class PreferenceSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=[c for c in Category.values if c != Category.EMERGENCY])
    channel = serializers.ChoiceField(choices=Channel.values)
    enabled = serializers.BooleanField()

    def create(self, validated_data: dict) -> dict:
        return validated_data


class AccountQuerySerializer(serializers.Serializer):
    society_id = serializers.IntegerField(min_value=1)

    def create(self, validated_data: dict) -> dict:
        return validated_data


class PlatformSenderSerializer(serializers.Serializer):
    """RWP's own sender, for sign-in codes."""

    channel = serializers.ChoiceField(choices=["email", "sms"])
    sender = serializers.CharField(max_length=200)
    host = serializers.RegexField(r"^[A-Za-z0-9.-]+$", max_length=200, required=False)
    port = serializers.ChoiceField(choices=PORTS, required=False)
    username = serializers.CharField(max_length=200, required=False, allow_blank=True)
    password = serializers.CharField(max_length=500, required=False, write_only=True, trim_whitespace=False)
    otp_template_id = serializers.CharField(max_length=100, required=False, allow_blank=True)
    is_active = serializers.BooleanField(default=True)

    def validate(self, attrs: dict) -> dict:
        if attrs["channel"] == "email":
            missing = {name: "Required for email" for name in ("host", "port", "username") if not attrs.get(name)}
            if missing:
                raise serializers.ValidationError(missing)
            serializers.EmailField().run_validation(attrs["sender"])
        elif attrs.get("host") or attrs.get("port"):
            raise serializers.ValidationError("A mail server is for email only")
        return attrs

    def create(self, validated_data: dict) -> dict:
        return validated_data


class SocietySenderSerializer(PlatformSenderSerializer):
    society_id = serializers.IntegerField(min_value=1)
    channel = serializers.ChoiceField(choices=Channel.values[1:])


class BroadcastSerializer(serializers.Serializer):
    society_id = serializers.IntegerField(min_value=1)
    title = serializers.CharField(max_length=150)
    body = serializers.CharField(max_length=300)
    request_id = serializers.UUIDField()
    audience = serializers.ChoiceField(choices=Broadcast.Audience.values, default="society")
    wing_id = serializers.IntegerField(min_value=1, required=False)
    flat_ids = serializers.ListField(
        child=serializers.IntegerField(min_value=1), required=False, allow_empty=False, max_length=500
    )

    def validate(self, attrs: dict) -> dict:
        for audience, name in (("wing", "wing_id"), ("flats", "flat_ids")):
            if (attrs["audience"] == audience) != (name in attrs):
                raise serializers.ValidationError({name: f"Give this exactly when the audience is {audience}"})
        return attrs

    def create(self, validated_data: dict) -> dict:
        return validated_data


class EmergencySerializer(serializers.Serializer):
    society_id = serializers.IntegerField(min_value=1)
    title = serializers.CharField(max_length=150)
    body = serializers.CharField(max_length=300)
    request_id = serializers.UUIDField()

    def create(self, validated_data: dict) -> dict:
        return validated_data


class SosSerializer(serializers.Serializer):
    flat_id = serializers.IntegerField(min_value=1)
    note = serializers.CharField(max_length=150, required=False, allow_blank=True, default="")

    def create(self, validated_data: dict) -> dict:
        return validated_data


class SosData(serializers.Serializer):
    flatId = serializers.IntegerField()
    told = serializers.IntegerField()


def _known_placeholders(value: str) -> str:
    if unknown(value):
        raise serializers.ValidationError(
            f"Unknown placeholder. Use only: {', '.join(PLACEHOLDERS)}"
        )
    return value


class TemplateSerializer(serializers.Serializer):
    society_id = serializers.IntegerField(min_value=1)
    event = serializers.RegexField(r"^[a-z_]+$", max_length=40)
    channel = serializers.ChoiceField(choices=Channel.values[1:])
    subject = serializers.CharField(max_length=150, required=False, allow_blank=True, validators=[_known_placeholders])
    body = serializers.CharField(max_length=1000, validators=[_known_placeholders])
    provider_template_id = serializers.CharField(max_length=100, required=False, allow_blank=True)

    def create(self, validated_data: dict) -> dict:
        return validated_data


class UpdateTemplateSerializer(ChangesSerializer):
    subject = serializers.CharField(max_length=150, required=False, allow_blank=True, validators=[_known_placeholders])
    body = serializers.CharField(max_length=1000, required=False, validators=[_known_placeholders])
    provider_template_id = serializers.CharField(max_length=100, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)


class BroadcastData(serializers.Serializer):
    broadcastId = serializers.IntegerField()
    societyId = serializers.IntegerField()
    title = serializers.CharField()
    body = serializers.CharField()
    audience = serializers.CharField()
    urgent = serializers.BooleanField()
    sentBy = serializers.CharField(allow_blank=True)
    createdAt = serializers.DateTimeField()
    recipients = serializers.IntegerField()
    deliveries = serializers.DictField()


class TemplateData(serializers.Serializer):
    templateId = serializers.IntegerField()
    societyId = serializers.IntegerField()
    event = serializers.CharField()
    channel = serializers.CharField()
    subject = serializers.CharField(allow_blank=True)
    body = serializers.CharField()
    providerTemplateId = serializers.CharField(allow_blank=True)
    isActive = serializers.BooleanField()


class NotificationData(serializers.Serializer):
    notificationId = serializers.IntegerField()
    societyId = serializers.IntegerField()
    category = serializers.CharField()
    event = serializers.CharField()
    title = serializers.CharField()
    body = serializers.CharField(allow_blank=True)
    data = serializers.DictField()
    readAt = serializers.DateTimeField(allow_null=True)
    createdAt = serializers.DateTimeField()


class PreferenceData(serializers.Serializer):
    category = serializers.CharField()
    channel = serializers.CharField()
    enabled = serializers.BooleanField()


class UnreadData(serializers.Serializer):
    unread = serializers.IntegerField()


class ChannelAccountData(serializers.Serializer):
    societyId = serializers.IntegerField()
    channel = serializers.CharField()
    sender = serializers.CharField()
    host = serializers.CharField(allow_blank=True)
    port = serializers.IntegerField(allow_null=True)
    username = serializers.CharField(allow_blank=True)
    otpTemplateId = serializers.CharField(allow_blank=True)
    isActive = serializers.BooleanField()
