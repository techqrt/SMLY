from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly.constants import Roles
from smly_apps.access.permission_registry import Perm
from smly_apps.common.permissions import has_permission, has_role
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import envelope, page_of
from smly_apps.system.serializers.request import ActivityLogSerializer, AuditLogSerializer
from smly_apps.system.serializers.response import ActivityEntry, AuditEntry, AuditEntryDetail
from smly_apps.system.views.logs import LogsView

TAGS = ["system"]
CanView = has_permission(Perm.audit_view)
IsRwp = has_role(Roles.rwp_super_admin)
AuditPage = envelope("AuditLogs", page_of("AuditLogRow", AuditEntry))
ActivityPage = envelope("ActivityLogs", page_of("ActivityLogRow", ActivityEntry))


def _list(operation_id: str, serializer, response):
    return extend_schema(
        methods=["GET"], operation_id=operation_id, parameters=[serializer], responses=response, tags=TAGS
    )


@SerializerValidations(serializer=AuditLogSerializer).validate
def _audit(request: Request) -> Response:
    return LogsView().audit_extract(request.params, request.scope)


@SerializerValidations(serializer=ActivityLogSerializer).validate
def _activity(request: Request) -> Response:
    return LogsView().activity_extract(request.params, request.scope)


class LogController:
    """`system/`, for RWP and, for their own society, its admins."""

    @_list("system_audit_logs_list", AuditLogSerializer, AuditPage)
    @api_view(["GET"])
    @permission_classes([CanView])
    def audit_logs(request: Request) -> Response:
        return _audit(request)

    @extend_schema(
        operation_id="system_audit_log", responses=envelope("AuditLogEntry", AuditEntryDetail()), tags=TAGS
    )
    @api_view(["GET"])
    @permission_classes([CanView])
    def audit_log(request: Request, log_id: int) -> Response:
        return LogsView().audit_entry_extract(request.scope, log_id)

    @_list("system_activity_logs_list", ActivityLogSerializer, ActivityPage)
    @api_view(["GET"])
    @permission_classes([CanView])
    def activity_logs(request: Request) -> Response:
        return _activity(request)


class SuperAdminLogController:
    """`super-admin/audit-logs/`, for RWP only."""

    @_list("super_admin_audit_logs_list", AuditLogSerializer, AuditPage)
    @api_view(["GET"])
    @permission_classes([IsRwp])
    def audit_logs(request: Request) -> Response:
        return _audit(request)
