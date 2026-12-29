from celery import shared_task

from smly_apps.archive.archiver import archive_old


@shared_task(ignore_result=True)
def archive_old_records() -> dict:
    return archive_old()
