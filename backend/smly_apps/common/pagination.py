from dataclasses import dataclass
from datetime import datetime, time
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from zoneinfo import ZoneInfo

from django.core.exceptions import FieldDoesNotExist
from django.core.paginator import Paginator
from django.db import models
from django.db.models import Q, QuerySet
from django.utils import timezone
from rest_framework import serializers

from smly.config import Configurations
from smly.constants import Constants
from smly_apps.common.plates import plate_form


@dataclass
class GetAll:
    values: str
    page_num: int
    limit: int
    sort_by: str
    sort_order: str
    filter_key: str
    filter_value: str
    search_key: str
    from_date: datetime | None = None
    to_date: datetime | None = None
    present_url: str = ""
    user_id: int | None = None


class GetAllSerializer(serializers.Serializer):
    """Base list input. Build a per-endpoint class with `get_all_serializer`.

    `sort_fields` and `filter_fields` map the public name to the ORM field.
    """

    sort_fields: dict[str, str] = {}
    filter_fields: dict[str, str] = {}

    values = serializers.CharField(max_length=500, required=False, default="")
    page_num = serializers.IntegerField(min_value=1, default=1)
    limit = serializers.IntegerField(
        min_value=1, max_value=Configurations.pagination_max_limit, default=Configurations.pagination_count
    )
    sort_by = serializers.CharField(max_length=100, required=False, default="")
    sort_order = serializers.ChoiceField(choices=["asc", "desc"], required=False, default="asc")
    filter_key = serializers.CharField(max_length=100, required=False, default="")
    filter_value = serializers.CharField(max_length=100, required=False, default="")
    search_key = serializers.CharField(max_length=100, required=False, default="")
    from_date = serializers.DateField(input_formats=["%Y-%m-%d"], required=False, default=None)
    to_date = serializers.DateField(input_formats=["%Y-%m-%d"], required=False, default=None)

    def validate_sort_by(self, value: str) -> str:
        return self._allowed(value, self.sort_fields)

    def validate_filter_key(self, value: str) -> str:
        return self._allowed(value, self.filter_fields)

    def validate(self, attrs: dict) -> dict:
        start, end = attrs.get("from_date"), attrs.get("to_date")
        if start and end and start > end:
            raise serializers.ValidationError({"from_date": "from_date cannot be after to_date"})
        return attrs

    def create(self, validated_data: dict) -> GetAll:
        validated_data["from_date"] = self._aware(validated_data.get("from_date"), time.min)
        validated_data["to_date"] = self._aware(validated_data.get("to_date"), time.max)
        return GetAll(**validated_data)

    @staticmethod
    def _allowed(value: str, fields: dict[str, str]) -> str:
        if not value:
            return ""
        if value not in fields:
            raise serializers.ValidationError(f"'{value}' is not allowed")
        return fields[value]

    @staticmethod
    def _aware(value, at: time) -> datetime | None:
        return timezone.make_aware(datetime.combine(value, at)) if value else None


def get_all_serializer(
    name: str, sort_fields: dict[str, str] | None = None, filter_fields: dict[str, str] | None = None
) -> type[GetAllSerializer]:
    return type(name, (GetAllSerializer,), {"sort_fields": sort_fields or {}, "filter_fields": filter_fields or {}})


def apply_list_params(
    queryset: QuerySet, params: GetAll, search_fields: tuple = (), date_field: str = "created_at"
) -> QuerySet:
    """Narrows an already scoped queryset. It never starts a new one."""
    if params.filter_key and params.filter_value:
        queryset = queryset.filter(**_filter_lookup(params.filter_key, params.filter_value))
    if params.search_key and search_fields:
        query = Q()
        for field in search_fields:
            # A plate is stored without spaces or dashes; a term of only those matches no plate.
            term = plate_form(params.search_key) if field.endswith("plate") else params.search_key
            if term:
                query |= Q(**{f"{field}__icontains": term})
        queryset = queryset.filter(query) if query else queryset.none()
    if params.from_date or params.to_date:
        queryset = _between(queryset, params, date_field)
    if params.sort_by:
        prefix = "-" if params.sort_order == "desc" else ""
        return queryset.order_by(f"{prefix}{params.sort_by}", "pk")
    return queryset if queryset.ordered else queryset.order_by("pk")


def _between(queryset: QuerySet, params: GetAll, date_field: str) -> QuerySet:
    """A calendar date on a stored moment means that day where the society is, not in UTC."""
    start, end = params.from_date, params.to_date
    name = date_field.removesuffix("__date")
    try:
        moment = isinstance(queryset.model._meta.get_field(name), models.DateTimeField)
    except FieldDoesNotExist:
        moment = False
    if moment:
        date_field, zone = name, _zone_for(queryset)
        start, end = (value and value.replace(tzinfo=zone) for value in (start, end))
    if start:
        queryset = queryset.filter(**{f"{date_field}__gte": start})
    if end:
        queryset = queryset.filter(**{f"{date_field}__lte": end})
    return queryset


def _zone_for(queryset: QuerySet) -> ZoneInfo:
    """The society's timezone when the list is of one society, otherwise the default one."""
    # Imported here: these modules import this one.
    from smly_apps.organizations.dates import zone_of
    from smly_apps.organizations.models import Society
    from smly_apps.organizations.settings_registry import DEFAULT_SETTINGS

    try:
        queryset.model._meta.get_field("society_id")
    except FieldDoesNotExist:
        return ZoneInfo(DEFAULT_SETTINGS["timezone"])
    ids = list(queryset.values_list("society_id", flat=True).order_by().distinct()[:2])
    society = Society.objects.select_related("organization").filter(pk__in=ids).first() if len(ids) == 1 else None
    return zone_of(society) if society else ZoneInfo(DEFAULT_SETTINGS["timezone"])


def _filter_lookup(field: str, value: str) -> dict:
    """Text fields match partially. A field declared as `name__exact` takes a number or true/false."""
    if field.endswith("__isnull"):
        if value not in ("true", "false"):
            raise serializers.ValidationError({"filter_value": "Give true or false"})
        # The public name says "has a value", the lookup asks "is empty".
        return {field: value == "false"}
    if field.endswith("__iexact"):
        return {field: plate_form(value) if field == "plate__iexact" else value}
    if not field.endswith("__exact"):
        return {f"{field}__icontains": value}
    if value in ("true", "false"):
        return {field: value == "true"}
    if value.isascii() and value.isdigit():
        return {field: int(value)}
    raise serializers.ValidationError({"filter_value": "Give a number, true or false"})


def paginate(queryset: QuerySet, params: GetAll) -> tuple[list, dict]:
    paginator = Paginator(queryset, params.limit)
    if params.page_num > paginator.num_pages:
        raise serializers.ValidationError({"page_num": Constants.page_num_exceeded})

    meta = {"presentPage": params.page_num, "totalPage": paginator.num_pages, "totalCount": paginator.count}
    if params.page_num < paginator.num_pages:
        meta["nextPageUrl"] = _page_url(params.present_url, params.page_num + 1)
    if params.page_num > 1:
        meta["previousPageUrl"] = _page_url(params.present_url, params.page_num - 1)
    return list(paginator.page(params.page_num).object_list), meta


def _page_url(url: str, page_num: int) -> str:
    parts = urlsplit(url)
    query = dict(parse_qsl(parts.query, keep_blank_values=True))
    query["page_num"] = page_num
    return urlunsplit(parts._replace(query=urlencode(query)))
