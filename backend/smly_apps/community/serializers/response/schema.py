"""Response shapes, used for the API schema."""
from rest_framework import serializers


def _int(**kwargs):
    return serializers.IntegerField(**kwargs)


def _text(**kwargs):
    return serializers.CharField(allow_blank=True, **kwargs)


def _time(**kwargs):
    return serializers.DateTimeField(**kwargs)


class CommunityFileData(serializers.Serializer):
    fileId = _int()
    name = _text()
    contentType = _text()
    size = _int()


class OwnReplyData(serializers.Serializer):
    flatId = _int()
    coming = serializers.BooleanField()
    people = _int()


class CommunityPostData(serializers.Serializer):
    postId = _int()
    societyId = _int()
    number = _int(allow_null=True)
    title = _text()
    body = _text()
    wingIds = serializers.ListField(child=_int())
    pinned = serializers.BooleanField()
    showsUntil = serializers.DateField(allow_null=True)
    startsAt = _time(allow_null=True)
    endsAt = _time(allow_null=True)
    place = _text()
    createdAt = _time()
    removedAt = _time(allow_null=True)
    publishedBy = _text(required=False)
    files = CommunityFileData(many=True)
    myReplies = OwnReplyData(many=True)


class EventReplyData(serializers.Serializer):
    flatId = _int()
    flatNumber = _text()
    buildingName = _text()
    coming = serializers.BooleanField()
    people = _int()
    repliedBy = _text()
    repliedAt = _time()
