from celery import shared_task

from smly_apps.service_providers.release import cancel_unanswered


@shared_task(ignore_result=True)
def cancel_unanswered_bookings() -> int:
    return cancel_unanswered()
