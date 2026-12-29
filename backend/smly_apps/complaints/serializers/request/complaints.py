from rest_framework import serializers

from smly_apps.complaints.dataclasses.request import (
    AssignRequest,
    CreateCategoryRequest,
    CreateComplaintRequest,
    FeedbackRequest,
    FileRequest,
    NoteRequest,
)
from smly_apps.complaints.models import Complaint
from smly_apps.organizations.serializers.request.organization import ChangesSerializer


def _id(**kwargs) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, **kwargs)


def _text(length: int, **kwargs) -> serializers.CharField:
    return serializers.CharField(max_length=length, **kwargs)


def _optional(length: int) -> serializers.CharField:
    return _text(length, required=False, allow_blank=True, default="")


def _priority(**kwargs) -> serializers.ChoiceField:
    return serializers.ChoiceField(choices=Complaint.Priority.values, required=False, **kwargs)


class CreateComplaintCategorySerializer(serializers.Serializer):
    society_id = _id()
    name = _text(100)

    def create(self, validated_data: dict) -> CreateCategoryRequest:
        return CreateCategoryRequest(**validated_data)


class UpdateComplaintCategorySerializer(ChangesSerializer):
    name = _text(100, required=False)
    is_active = serializers.BooleanField(required=False)


class CreateComplaintSerializer(serializers.Serializer):
    society_id = _id()
    category_id = _id()
    title = _text(150)
    description = _text(2000)
    flat_id = _id(required=False, allow_null=True, default=None)
    place = _optional(150)
    priority = _priority(default=Complaint.Priority.NORMAL.value)

    def create(self, validated_data: dict) -> CreateComplaintRequest:
        return CreateComplaintRequest(**validated_data)


class UpdateComplaintSerializer(ChangesSerializer):
    category_id = _id(required=False)
    title = _text(150, required=False)
    description = _text(2000, required=False)
    place = _text(150, required=False, allow_blank=True)
    priority = _priority()


class AssignComplaintSerializer(serializers.Serializer):
    admin_id = _id(required=False, default=None)
    staff_id = _id(required=False, default=None)
    provider_id = _id(required=False, default=None)
    note = _optional(300)

    def validate(self, attrs: dict) -> dict:
        if sum(bool(attrs[name]) for name in ("admin_id", "staff_id", "provider_id")) != 1:
            raise serializers.ValidationError("Give exactly one of admin_id, staff_id or provider_id")
        return attrs

    def create(self, validated_data: dict) -> AssignRequest:
        return AssignRequest(**validated_data)


class ComplaintNoteSerializer(serializers.Serializer):
    note = _optional(500)

    def create(self, validated_data: dict) -> NoteRequest:
        return NoteRequest(**validated_data)


class ComplaintReasonSerializer(serializers.Serializer):
    """Rejecting and sending back need a reason."""

    note = _text(500)

    def create(self, validated_data: dict) -> NoteRequest:
        return NoteRequest(**validated_data)


class ComplaintFeedbackSerializer(serializers.Serializer):
    rating = serializers.IntegerField(min_value=1, max_value=5)
    comment = _optional(500)

    def create(self, validated_data: dict) -> FeedbackRequest:
        return FeedbackRequest(**validated_data)


class ComplaintFileSerializer(serializers.Serializer):
    file = serializers.FileField()

    def create(self, validated_data: dict) -> FileRequest:
        return FileRequest(**validated_data)
