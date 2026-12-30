from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly.constants import Roles
from smly_apps.access.permission_registry import Perm
from smly_apps.common.permissions import IsMember, has_permission, has_role
from smly_apps.common.swagger import envelope
from smly_apps.reports.serializers import response as shapes
from smly_apps.reports.views.dashboards import DashboardView

TAGS = ["dashboards"]
CanViewReports = has_permission(Perm.report_view)
IsRwp = has_role(Roles.rwp_super_admin)


def _schema(operation_id: str, name: str, shape):
    return extend_schema(
        methods=["GET"], operation_id=operation_id, responses=envelope(name, shape()), tags=TAGS
    )


class MyDashboardController:
    """`reports/dashboard/`: what the caller's roles let them see."""

    @_schema("reports_dashboard", "MyDashboard", shapes.MyDashboard)
    @api_view(["GET"])
    @permission_classes([IsMember])
    def get(request: Request) -> Response:
        return DashboardView().mine_extract(request.scope, request.user)


class SocietyDashboardController:
    """`societies/{id}/...`, for the society's admin and RWP."""

    @_schema("society_dashboard", "SocietyDashboard", shapes.SocietyDashboard)
    @api_view(["GET"])
    @permission_classes([CanViewReports])
    def dashboard(request: Request, society_id: int) -> Response:
        return DashboardView().society_extract(request.scope, society_id)

    @_schema("society_statistics", "SocietyStatistics", shapes.SocietyStatistics)
    @api_view(["GET"])
    @permission_classes([CanViewReports])
    def statistics(request: Request, society_id: int) -> Response:
        return DashboardView().society_statistics_extract(request.scope, society_id)


class SuperAdminDashboardController:
    """`super-admin/...`, for RWP only."""

    @_schema("super_admin_dashboard", "OrganizationDashboard", shapes.OrganizationDashboard)
    @api_view(["GET"])
    @permission_classes([IsRwp])
    def dashboard(request: Request) -> Response:
        return DashboardView().organization_extract(request.scope)

    @_schema("super_admin_financial_summary", "OrganizationMoney", shapes.OrganizationMoney)
    @api_view(["GET"])
    @permission_classes([IsRwp])
    def financial_summary(request: Request) -> Response:
        return DashboardView().organization_financial_extract(request.scope)

    @_schema("super_admin_operational_summary", "OrganizationOperations", shapes.OrganizationOperations)
    @api_view(["GET"])
    @permission_classes([IsRwp])
    def operational_summary(request: Request) -> Response:
        return DashboardView().organization_operational_extract(request.scope)

    @_schema("super_admin_society_dashboard", "SuperSocietyDashboard", shapes.SocietyDashboard)
    @api_view(["GET"])
    @permission_classes([IsRwp])
    def society_dashboard(request: Request, society_id: int) -> Response:
        return DashboardView().society_extract(request.scope, society_id)

    @_schema("super_admin_society_financial_summary", "SocietyMoney", shapes.SocietyMoney)
    @api_view(["GET"])
    @permission_classes([IsRwp])
    def society_financial_summary(request: Request, society_id: int) -> Response:
        return DashboardView().society_financial_extract(request.scope, society_id)
