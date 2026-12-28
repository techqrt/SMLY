from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, parser_classes, permission_classes
from rest_framework.parsers import MultiPartParser
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope
from smly_apps.units.controllers.unit import TAGS, CanManage
from smly_apps.units.serializers.request.unit import ImportSerializer
from smly_apps.units.serializers.response.schema import ImportData
from smly_apps.units.views.bulk_import import BulkImportView

ImportResponse = envelope("UnitImport", ImportData())


@SerializerValidations(serializer=ImportSerializer).validate
def _import(request: Request) -> Response:
    return BulkImportView().import_extract(request.params, request.scope, request.user)


class BulkImportController:
    @extend_schema(
        request={"multipart/form-data": ImportSerializer},
        responses=SwaggerPage.response(response=ImportResponse, status_code=201),
        tags=TAGS,
    )
    @api_view(["POST"])
    @parser_classes([MultiPartParser])
    @permission_classes([CanManage])
    def bulk_import(request: Request) -> Response:
        return _import(request)
