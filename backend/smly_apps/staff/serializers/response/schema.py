"""Response shapes, used for the API schema."""
from rest_framework import serializers


class StaffData(serializers.Serializer):
    staffId = serializers.IntegerField()
    userId = serializers.IntegerField(allow_null=True)
    name = serializers.CharField()
    phone = serializers.CharField(allow_blank=True)
    staffType = serializers.CharField()
    societyId = serializers.IntegerField()
    joinedOn = serializers.DateField()
    leftOn = serializers.DateField(allow_null=True)
