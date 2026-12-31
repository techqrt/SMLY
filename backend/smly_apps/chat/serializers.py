from rest_framework import serializers

from smly_apps.common.pagination import get_all_serializer

FILTERS = {"societyId": "society_id__exact"}
ReportList = get_all_serializer("ChatReportListSerializer", {}, FILTERS)
MuteList = get_all_serializer("ChatMuteListSerializer", {}, FILTERS)


def _id(**kwargs) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, **kwargs)


class _Plain(serializers.Serializer):
    def create(self, validated_data: dict) -> dict:
        return validated_data


class MessagesQuerySerializer(_Plain):
    society_id = _id()
    before_id = _id(required=False, default=None)
    after_id = _id(required=False, default=None)
    limit = serializers.IntegerField(min_value=1, max_value=100, required=False, default=50)


class SendSerializer(_Plain):
    society_id = _id()
    text = serializers.CharField(max_length=2000, required=False, allow_blank=True, default="")
    photo = serializers.FileField(required=False, default=None)


class ReadSerializer(_Plain):
    society_id = _id()
    message_id = _id()


class PushSerializer(_Plain):
    society_id = _id()
    enabled = serializers.BooleanField()


class ReportSerializer(_Plain):
    reason = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")


class MuteSerializer(_Plain):
    message_id = _id()


class ChatMessageData(serializers.Serializer):
    messageId = serializers.IntegerField()
    societyId = serializers.IntegerField()
    sender = serializers.CharField()
    mine = serializers.BooleanField()
    text = serializers.CharField()
    hasPhoto = serializers.BooleanField()
    removed = serializers.BooleanField()
    createdAt = serializers.DateTimeField()


class ChatPageData(serializers.Serializer):
    messages = ChatMessageData(many=True)
    hasMore = serializers.BooleanField()
    unread = serializers.IntegerField()
    pushEnabled = serializers.BooleanField()
    muted = serializers.BooleanField()
    removedIds = serializers.ListField(child=serializers.IntegerField())


class ChatReportData(serializers.Serializer):
    reportId = serializers.IntegerField()
    messageId = serializers.IntegerField()
    sender = serializers.CharField()
    text = serializers.CharField()
    removedAt = serializers.DateTimeField(allow_null=True)
    reason = serializers.CharField()
    reportedBy = serializers.CharField()
    createdAt = serializers.DateTimeField()


class ChatMuteData(serializers.Serializer):
    muteId = serializers.IntegerField()
    name = serializers.CharField()
    createdAt = serializers.DateTimeField()


class ChatPushData(serializers.Serializer):
    pushEnabled = serializers.BooleanField()


class ChatLinkData(serializers.Serializer):
    url = serializers.CharField()
    expiresIn = serializers.IntegerField()
