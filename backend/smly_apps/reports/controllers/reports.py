from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import envelope
from smly_apps.reports.catalog import REPORTS
from smly_apps.reports.controllers.dashboards import CanViewReports, IsRwp
from smly_apps.reports.serializers.request import ExportSerializer, PageSerializer, ReportSerializer
from smly_apps.reports.serializers.response import ReportPage
from smly_apps.reports.throttles import ReportExportThrottle
from smly_apps.reports.views.reports import ReportsView

TAGS = ["reports"]
ReportResponse = envelope("SocietyReport", ReportPage())
FileSchema = OpenApiResponse(response=OpenApiTypes.BINARY, description="The file")


def _report(name: str):
    @SerializerValidations(serializer=ReportSerializer).validate
    def handle(request: Request) -> Response:
        return ReportsView().report_extract(name, request.params, request.scope)

    @extend_schema(
        methods=["GET"], operation_id=f"report_{name.replace('-', '_')}", parameters=[ReportSerializer],
        responses=ReportResponse, tags=TAGS,
    )
    @api_view(["GET"])
    @permission_classes([CanViewReports])
    def view(request: Request) -> Response:
        return handle(request)

    return view


report_views = {name: _report(name) for name in REPORTS}


@SerializerValidations(serializer=PageSerializer).validate
def _consolidated(request: Request) -> Response:
    return ReportsView().consolidated_extract(request.params, request.scope)


def _export(kind: str):
    @SerializerValidations(serializer=ExportSerializer).validate
    def handle(request: Request):
        return ReportsView().export_extract(kind, request.params, request.scope, request.user)

    @extend_schema(
        methods=["GET"], operation_id=f"report_export_{kind}", parameters=[ExportSerializer],
        responses={200: FileSchema}, tags=TAGS,
    )
    @api_view(["GET"])
    @permission_classes([CanViewReports])
    @throttle_classes([ReportExportThrottle])
    def view(request: Request):
        return handle(request)

    return view


export_views = {kind: _export(kind) for kind in ("pdf", "excel", "csv")}


class ConsolidatedReportController:
    """`super-admin/reports/`, for RWP only."""

    @extend_schema(
        methods=["GET"], operation_id="super_admin_reports", parameters=[PageSerializer],
        responses=ReportResponse, tags=TAGS,
    )
    @api_view(["GET"])
    @permission_classes([IsRwp])
    def get(request: Request) -> Response:
        return _consolidated(request)
