import datetime as dt
import os

from django.conf import settings
from django.utils import timezone
from rest_framework.response import Response

from smly_apps.common.responses import success_response
from smly_apps.system.backup.crypto import BackupKeyError, read_key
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


def _key_usable() -> bool:
    try:
        return bool([read_key(text) for text in settings.BACKUP_KEYS])
    except BackupKeyError:
        return False


def _files_there(run: BackupRun) -> bool:
    # `isfile` answers False for a folder that cannot be read, where `Path.is_file` raises.
    return all(os.path.isfile(os.path.join(settings.BACKUP_DIR, name)) for name in run.files)


def backup_health() -> dict:
    """What is wrong, if anything. Also on RWP's dashboard: a stopped scheduler can tell nobody."""
    completed = BackupRun.objects.filter(status=BackupRun.Status.COMPLETED)
    last = completed.order_by("-started_at", "-pk").first()
    kept = list(completed.filter(removed_at__isnull=True))
    there = [run for run in kept if settings.BACKUP_DIR and _files_there(run)]
    return {
        "configured": configured(),
        "keyUsable": _key_usable(),
        "overdue": last is None or timezone.now() - last.started_at > LATE_AFTER,
        "filesMissing": bool(settings.BACKUP_DIR) and len(there) < len(kept),
        "copiesKept": len(there),
    }


class BackupView:
    data_get = "Data fetched successfully"

    def status_extract(self) -> Response:
        last = (
            BackupRun.objects.filter(status=BackupRun.Status.COMPLETED).order_by("-started_at", "-pk").first()
        )
        return success_response(
            self.data_get,
            {
                **backup_health(),
                "keepLimit": settings.BACKUP_KEEP,
                "lastSuccess": _data(last) if last else None,
                "runs": [_data(run) for run in BackupRun.objects.order_by("-started_at", "-pk")[:SHOWN]],
            },
        )
