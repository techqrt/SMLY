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
    editedAt = _time(allow_null=True)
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


class PollOptionData(serializers.Serializer):
    optionId = _int()
    text = _text()


class PollFlatData(serializers.Serializer):
    flatId = _int()
    canVote = serializers.BooleanField()
    voted = serializers.BooleanField()


class PollData(serializers.Serializer):
    pollId = _int()
    societyId = _int()
    question = _text()
    details = _text()
    wingIds = serializers.ListField(child=_int())
    voters = _text()
    closesAt = _time()
    closedAt = _time(allow_null=True)
    closeReason = _text()
    createdAt = _time()
    withdrawnAt = _time(required=False, allow_null=True)
    withdrawReason = _text(required=False)
    isOpen = serializers.BooleanField()
    publishedBy = _text(required=False)
    options = PollOptionData(many=True)
    myFlats = PollFlatData(many=True)


class PollResultData(serializers.Serializer):
    optionId = _int()
    text = _text()
    votes = _int(allow_null=True)


class PollResultsData(serializers.Serializer):
    pollId = _int()
    isOpen = serializers.BooleanField()
    totalVotes = _int()
    countsHidden = serializers.BooleanField()
    options = PollResultData(many=True)
