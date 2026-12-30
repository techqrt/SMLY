from rest_framework import serializers

from smly.config import Configurations
from smly_apps.system.dataclasses.request import ActivityQuery, AuditQuery


def _id():
    return serializers.IntegerField(min_value=1, required=False, default=None)


def _text():
    return serializers.CharField(max_length=100, required=False, default="")


def _date():
    return serializers.DateField(input_formats=["%Y-%m-%d"], required=False, default=None)


class LogSerializer(serializers.Serializer):
    page_num = serializers.IntegerField(min_value=1, default=1)
    limit = serializers.IntegerField(
        min_value=1, max_value=Configurations.pagination_max_limit, default=Configurations.pagination_count
    )
    from_date = _date()
    to_date = _date()
    society_id = _id()
    action = _text()

    def validate(self, attrs: dict) -> dict:
        start, end = attrs.get("from_date"), attrs.get("to_date")
        if start and end and start > end:
            raise serializers.ValidationError({"from_date": "from_date cannot be after to_date"})
        return attrs


class AuditLogSerializer(LogSerializer):
    actor_id = _id()
    record_type = _text()
    record_id = _text()

    def create(self, validated_data: dict) -> AuditQuery:
        return AuditQuery(**validated_data)


class ActivityLogSerializer(LogSerializer):
    person_id = _id()

    def create(self, validated_data: dict) -> ActivityQuery:
        return ActivityQuery(**validated_data)
