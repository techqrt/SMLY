from celery import shared_task

from smly_apps.system.backup.run import BackupBusy, back_up, configured


@shared_task
def daily_backup() -> str:
    """Does nothing until a folder and a key are set; `system/backup-status/` shows that."""
    if not configured():
        return "not configured"
    try:
        return back_up().status
    except BackupBusy:
        return "already running"
