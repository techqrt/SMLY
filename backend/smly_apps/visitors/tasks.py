from celery import shared_task

from smly_apps.visitors.closing import close_forgotten


@shared_task(ignore_result=True)
def close_forgotten_entries() -> int:
    return close_forgotten()
