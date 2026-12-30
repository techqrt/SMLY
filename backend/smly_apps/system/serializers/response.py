"""Shapes of the logs, for the API schema only."""
from rest_framework import serializers


class AuditEntry(serializers.Serializer):
    logId = serializers.IntegerField()
    action = serializers.CharField()
    recordType = serializers.CharField()
    recordId = serializers.CharField()
    societyId = serializers.IntegerField(allow_null=True)
    actorId = serializers.IntegerField(allow_null=True)
    actorName = serializers.CharField(allow_null=True)
    createdAt = serializers.DateTimeField()


class AuditEntryDetail(AuditEntry):
    oldValues = serializers.JSONField(allow_null=True)
    newValues = serializers.JSONField(allow_null=True)
    ipAddress = serializers.CharField(allow_null=True)
    userAgent = serializers.CharField()
    requestId = serializers.CharField()


class ActivityEntry(serializers.Serializer):
    logId = serializers.IntegerField()
    action = serializers.CharField()
    userId = serializers.IntegerField()
    userName = serializers.CharField()
    method = serializers.CharField(allow_null=True)
    ipAddress = serializers.CharField(allow_null=True)
    userAgent = serializers.CharField()
    createdAt = serializers.DateTimeField()
