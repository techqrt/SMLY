import datetime as dt

from django.conf import settings
from django.utils import timezone
from rest_framework.response import Response

from smly_apps.common.responses import success_response
from smly_apps.system.backup.run import configured
from smly_apps.system.models import BackupRun

# A daily backup with a couple of hours' grace.
LATE_AFTER = dt.timedelta(hours=26)
SHOWN = 10


def _data(run: BackupRun) -> dict:
    return {
        "startedAt": run.started_at, "finishedAt": run.finished_at, "status": run.status,
        "sizeBytes": run.size, "errorType": run.error_type or None,
    }


class BackupView:
    data_get = "Data fetched successfully"

    def status_extract(self) -> Response:
        completed = BackupRun.objects.filter(status=BackupRun.Status.COMPLETED).order_by("-started_at", "-pk")
        last = completed.first()
        return success_response(
            self.data_get,
            {
                "configured": configured(),
                "overdue": last is None or timezone.now() - last.started_at > LATE_AFTER,
                "copiesKept": completed.filter(removed_at__isnull=True).count(),
                "keepLimit": settings.BACKUP_KEEP,
                "lastSuccess": _data(last) if last else None,
                "runs": [_data(run) for run in BackupRun.objects.order_by("-started_at", "-pk")[:SHOWN]],
            },
        )
