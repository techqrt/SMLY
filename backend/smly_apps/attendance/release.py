"""When a household moves out, its workers are no longer the flat's. Call inside the transaction."""
from django.utils import timezone

from smly_apps.attendance.models import WorkerFlat
from smly_apps.residents.models import Occupancy


def release_empty_flat(flat_id: int) -> None:
    if Occupancy.objects.filter(flat_id=flat_id, end_date__isnull=True, lives_here=True).exists():
        return
    WorkerFlat.objects.filter(flat_id=flat_id, ended_at__isnull=True).update(ended_at=timezone.now())
