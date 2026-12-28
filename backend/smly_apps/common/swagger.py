from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse
from rest_framework import serializers


class SwaggerPage:
    @staticmethod
    def response(description: str = "Success", response: type | None = None, status_code: int = 200) -> dict:
        return {status_code: OpenApiResponse(description=description, response=response)}

    @staticmethod
    def get_all_parameters(sort_fields: tuple = (), filter_fields: tuple = ()) -> list:
        parameters = [
            ("values", OpenApiTypes.STR, "Comma separated columns", None),
            ("page_num", OpenApiTypes.INT, "Page number", None),
            ("limit", OpenApiTypes.INT, "Records per page, at most 100", None),
            ("sort_by", OpenApiTypes.STR, "Field to sort by", list(sort_fields) or None),
            ("sort_order", OpenApiTypes.STR, "Sort direction", ["asc", "desc"]),
            ("filter_key", OpenApiTypes.STR, "Field to filter by", list(filter_fields) or None),
            ("filter_value", OpenApiTypes.STR, "Filter value", None),
            ("search_key", OpenApiTypes.STR, "Search text", None),
            ("from_date", OpenApiTypes.DATE, "YYYY-MM-DD", None),
            ("to_date", OpenApiTypes.DATE, "YYYY-MM-DD", None),
        ]
        return [
            OpenApiParameter(name=name, type=kind, description=text, enum=enum, required=False)
            for name, kind, text, enum in parameters
        ]


def envelope(name: str, data: serializers.Field | None = None) -> type:
    fields = {"status": serializers.BooleanField(), "message": serializers.CharField()}
    if data is not None:
        fields["data"] = data
    return type(f"{name}Response", (serializers.Serializer,), fields)


def page_of(name: str, item: type[serializers.Serializer]) -> serializers.Serializer:
    fields = {
        "data": item(many=True),
        "presentPage": serializers.IntegerField(),
        "totalPage": serializers.IntegerField(),
        "totalCount": serializers.IntegerField(),
        "nextPageUrl": serializers.CharField(required=False),
        "previousPageUrl": serializers.CharField(required=False),
    }
    return type(f"{name}Page", (serializers.Serializer,), fields)()
