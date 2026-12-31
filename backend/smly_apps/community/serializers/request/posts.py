from rest_framework import serializers

from smly_apps.common.fields import LocalDateTimeField
from smly_apps.community.dataclasses.request import (
    CreateAnnouncementRequest,
    CreateEventRequest,
    CreatePollRequest,
    CreatePostRequest,
    FileRequest,
    ReasonRequest,
    ReplyRequest,
    VoteRequest,
)
from smly_apps.community.models import Poll
from smly_apps.organizations.serializers.request.organization import ChangesSerializer


YEARS = (2000, 2100)


def _id(**kwargs) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, **kwargs)


def _title(**kwargs) -> serializers.CharField:
    return serializers.CharField(max_length=150, **kwargs)


def _body(**kwargs) -> serializers.CharField:
    return serializers.CharField(max_length=5000, **kwargs)


def _wings(**kwargs) -> serializers.ListField:
    return serializers.ListField(child=_id(), max_length=100, **kwargs)


def _place(**kwargs) -> serializers.CharField:
    return serializers.CharField(max_length=150, allow_blank=True, **kwargs)


class WallClockField(LocalDateTimeField):
    """Without a zone, a clock at the society (the view adds its timezone); a stated zone is kept."""

    def to_internal_value(self, value):
        parsed = super().to_internal_value(value)
        # Far outside this, a saved time cannot be read back from the database.
        if not YEARS[0] <= parsed.year <= YEARS[1]:
            raise serializers.ValidationError(f"Give a year from {YEARS[0]} to {YEARS[1]}")
        return parsed


class CreateNoticeSerializer(serializers.Serializer):
    society_id = _id()
    title = _title()
    body = _body()
    wing_ids = _wings(required=False, default=list)
    notify = serializers.BooleanField(required=False, default=True)

    def create(self, validated_data: dict) -> CreatePostRequest:
        return CreatePostRequest(**validated_data)


class CreateAnnouncementSerializer(CreateNoticeSerializer):
    pinned = serializers.BooleanField(required=False, default=False)
    shows_until = serializers.DateField(required=False, allow_null=True, default=None)

    def create(self, validated_data: dict) -> CreateAnnouncementRequest:
        return CreateAnnouncementRequest(**validated_data)


class CreateEventSerializer(CreateNoticeSerializer):
    starts_at = WallClockField()
    ends_at = WallClockField()
    place = _place(required=False, default="")

    def create(self, validated_data: dict) -> CreateEventRequest:
        return CreateEventRequest(**validated_data)


class UpdateNoticeSerializer(ChangesSerializer):
    notify = serializers.BooleanField(required=False)
    title = _title(required=False)
    body = _body(required=False)
    wing_ids = _wings(required=False)


class UpdateAnnouncementSerializer(UpdateNoticeSerializer):
    pinned = serializers.BooleanField(required=False)
    shows_until = serializers.DateField(required=False, allow_null=True)


class UpdateEventSerializer(UpdateNoticeSerializer):
    starts_at = WallClockField(required=False)
    ends_at = WallClockField(required=False)
    place = _place(required=False)


class EventReplySerializer(serializers.Serializer):
    flat_id = _id()
    coming = serializers.BooleanField()
    people = serializers.IntegerField(min_value=1, max_value=20, required=False, default=1)

    def create(self, validated_data: dict) -> ReplyRequest:
        return ReplyRequest(**validated_data)


class CreatePollSerializer(serializers.Serializer):
    society_id = _id()
    question = serializers.CharField(max_length=200)
    details = serializers.CharField(max_length=2000, required=False, allow_blank=True, default="")
    options = serializers.ListField(child=serializers.CharField(max_length=150), min_length=2, max_length=10)
    wing_ids = _wings(required=False, default=list)
    voters = serializers.ChoiceField(choices=Poll.Voters.values)
    closes_at = WallClockField()
    notify = serializers.BooleanField(required=False, default=True)

    def validate_options(self, value: list) -> list:
        if len({text.casefold() for text in value}) != len(value):
            raise serializers.ValidationError("Each option must be different")
        return value

    def create(self, validated_data: dict) -> CreatePollRequest:
        return CreatePollRequest(**validated_data)


class PollVoteSerializer(serializers.Serializer):
    flat_id = _id()
    option_id = _id()

    def create(self, validated_data: dict) -> VoteRequest:
        return VoteRequest(**validated_data)


class PollReasonSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=300)

    def create(self, validated_data: dict) -> ReasonRequest:
        return ReasonRequest(**validated_data)


class CommunityFileSerializer(serializers.Serializer):
    file = serializers.FileField()

    def create(self, validated_data: dict) -> FileRequest:
        return FileRequest(**validated_data)
