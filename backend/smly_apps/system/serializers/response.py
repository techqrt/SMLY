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


class BackupEntry(serializers.Serializer):
    startedAt = serializers.DateTimeField()
    finishedAt = serializers.DateTimeField(allow_null=True)
    status = serializers.CharField(help_text="running, completed or failed")
    sizeBytes = serializers.IntegerField()
    errorType = serializers.CharField(allow_null=True)


class BackupHealth(serializers.Serializer):
    configured = serializers.BooleanField()
    keyUsable = serializers.BooleanField()
    overdue = serializers.BooleanField(help_text="No successful backup in the last 26 hours")
    filesMissing = serializers.BooleanField(help_text="A kept backup is not in the folder")
    copiesKept = serializers.IntegerField()


class BackupStatus(BackupHealth):
    keepLimit = serializers.IntegerField()
    lastSuccess = BackupEntry(allow_null=True)
    runs = BackupEntry(many=True)
