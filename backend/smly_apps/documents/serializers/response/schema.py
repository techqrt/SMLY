"""Response shapes, used for the API schema."""
from rest_framework import serializers


def _int(**kwargs):
    return serializers.IntegerField(**kwargs)


def _text(**kwargs):
    return serializers.CharField(allow_blank=True, **kwargs)


class DocumentCategoryData(serializers.Serializer):
    categoryId = _int()
    societyId = _int()
    name = _text()
    isActive = serializers.BooleanField()


class DocumentData(serializers.Serializer):
    documentId = _int()
    societyId = _int()
    categoryId = _int()
    categoryName = _text()
    title = _text()
    description = _text()
    wingIds = serializers.ListField(child=_int())
    fileName = _text()
    contentType = _text()
    size = _int()
    createdAt = serializers.DateTimeField()
    adminsOnly = serializers.BooleanField(required=False)
    uploadedBy = _text(required=False)
    archivedAt = serializers.DateTimeField(required=False, allow_null=True)
