from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.common.swagger import envelope
from smly_apps.system.controllers.logs import TAGS, IsRwp
from smly_apps.system.serializers.response import BackupStatus
from smly_apps.system.views.backup import BackupView


class BackupController:
    """`system/backup-status/`, for RWP only. There is no download and no restore here."""

    @extend_schema(
        operation_id="system_backup_status", responses=envelope("BackupStatus", BackupStatus()), tags=TAGS
    )
    @api_view(["GET"])
    @permission_classes([IsRwp])
    def status(request: Request) -> Response:
        return BackupView().status_extract()
