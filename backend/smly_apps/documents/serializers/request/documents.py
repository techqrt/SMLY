from rest_framework import serializers

from smly_apps.documents.dataclasses.request import CreateCategoryRequest, UploadDocumentRequest
from smly_apps.organizations.serializers.request.organization import ChangesSerializer


def _id(**kwargs) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, **kwargs)


def _title(**kwargs) -> serializers.CharField:
    return serializers.CharField(max_length=150, **kwargs)


def _description(**kwargs) -> serializers.CharField:
    return serializers.CharField(max_length=2000, allow_blank=True, **kwargs)


def _wings(**kwargs) -> serializers.ListField:
    return serializers.ListField(child=_id(), max_length=100, **kwargs)


class DefaultTrueField(serializers.BooleanField):
    """In a multipart form a missing checkbox reads as false; this one keeps its default."""

    default_empty_html = serializers.empty


class SentBooleanField(serializers.BooleanField):
    """Has to be sent: a multipart form otherwise reads a missing field as false."""

    default_empty_html = serializers.empty


class CreateDocumentCategorySerializer(serializers.Serializer):
    society_id = _id()
    name = serializers.CharField(max_length=100)

    def create(self, validated_data: dict) -> CreateCategoryRequest:
        return CreateCategoryRequest(**validated_data)


class UpdateDocumentCategorySerializer(ChangesSerializer):
    name = serializers.CharField(max_length=100, required=False)
    is_active = serializers.BooleanField(required=False)


class UploadDocumentSerializer(serializers.Serializer):
    society_id = _id()
    category_id = _id()
    title = _title()
    description = _description(required=False, default="")
    wing_ids = _wings(required=False, default=list)
    # Required, so that a misspelt field never publishes a document to every resident.
    admins_only = SentBooleanField()
    notify = DefaultTrueField(required=False, default=True)
    replaces_id = _id(required=False, default=None)
    file = serializers.FileField()

    def validate(self, attrs: dict) -> dict:
        sent = self.initial_data
        if hasattr(sent, "getlist") and len(sent.getlist("admins_only")) > 1:
            raise serializers.ValidationError({"admins_only": "Send this once"})
        return attrs

    def create(self, validated_data: dict) -> UploadDocumentRequest:
        return UploadDocumentRequest(**validated_data)


class UpdateDocumentSerializer(ChangesSerializer):
    category_id = _id(required=False)
    title = _title(required=False)
    description = _description(required=False)
    wing_ids = _wings(required=False)
    admins_only = serializers.BooleanField(required=False)
    notify = serializers.BooleanField(required=False)
