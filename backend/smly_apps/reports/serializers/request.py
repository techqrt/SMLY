from rest_framework import serializers

from smly.config import Configurations
from smly_apps.common.fields import bounded_date
from smly_apps.reports.catalog import CONSOLIDATED, REPORTS
from smly_apps.reports.dataclasses.request import ReportQuery

LONGEST = 365
"""Days between the two dates: one year, both ends included."""


def _building():
    return serializers.IntegerField(min_value=1, max_value=2**63 - 1, required=False, default=None)


class PeriodSerializer(serializers.Serializer):
    from_date = bounded_date()
    to_date = bounded_date()

    def validate(self, attrs: dict) -> dict:
        start, end = attrs.get("from_date"), attrs.get("to_date")
        if start and end:
            check_period(start, end)
        return attrs

    def create(self, validated_data: dict) -> ReportQuery:
        return ReportQuery(**validated_data)


def check_period(start, end) -> None:
    """Also used once a missing date has been filled in."""
    if start > end:
        raise serializers.ValidationError({"from_date": "from_date cannot be after to_date"})
    if (end - start).days > LONGEST:
        raise serializers.ValidationError({"from_date": "A report covers at most one year"})


class PageSerializer(PeriodSerializer):
    page_num = serializers.IntegerField(min_value=1, default=1)
    limit = serializers.IntegerField(
        min_value=1, max_value=Configurations.pagination_max_limit, default=Configurations.pagination_count
    )


class ReportSerializer(PageSerializer):
    society_id = serializers.IntegerField(min_value=1)
    group_by = serializers.ChoiceField(choices=["month", "quarter", "year"], required=False, default="month")
    building_id = _building()


class ExportSerializer(PeriodSerializer):
    report = serializers.ChoiceField(choices=[*REPORTS, CONSOLIDATED])
    society_id = serializers.IntegerField(min_value=1, required=False, default=None)
    group_by = serializers.ChoiceField(choices=["month", "quarter", "year"], required=False, default="month")
    building_id = _building()

    def validate(self, attrs: dict) -> dict:
        attrs = super().validate(attrs)
        if attrs["report"] != CONSOLIDATED and not attrs["society_id"]:
            raise serializers.ValidationError({"society_id": "This field is required."})
        return attrs
