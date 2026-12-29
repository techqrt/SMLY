from rest_framework import serializers

from smly_apps.common.pagination import get_all_serializer
from smly_apps.notifications.email import PORTS
from smly_apps.notifications.models import Category, Channel

SORT = {"createdAt": "created_at"}
FILTERS = {"category": "category__iexact", "societyId": "society_id__exact"}
NotificationList = get_all_serializer("NotificationListSerializer", SORT, FILTERS)


class PreferenceSerializer(serializers.Serializer):
    category = serializers.ChoiceField(choices=Category.values)
    channel = serializers.ChoiceField(choices=Channel.values)
    enabled = serializers.BooleanField()

    def create(self, validated_data: dict) -> dict:
        return validated_data


class AccountQuerySerializer(serializers.Serializer):
    society_id = serializers.IntegerField(min_value=1)

    def create(self, validated_data: dict) -> dict:
        return validated_data


class EmailAccountSerializer(serializers.Serializer):
    society_id = serializers.IntegerField(min_value=1)
    channel = serializers.ChoiceField(choices=["email"])
    sender = serializers.EmailField()
    host = serializers.RegexField(r"^[A-Za-z0-9.-]+$", max_length=200)
    port = serializers.ChoiceField(choices=PORTS)
    username = serializers.CharField(max_length=200)
    password = serializers.CharField(max_length=300, required=False, write_only=True, trim_whitespace=False)
    is_active = serializers.BooleanField(default=True)

    def create(self, validated_data: dict) -> dict:
        return validated_data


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
    host = serializers.CharField()
    port = serializers.IntegerField()
    username = serializers.CharField()
    isActive = serializers.BooleanField()
