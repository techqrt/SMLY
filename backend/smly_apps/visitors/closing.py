"""Nobody stays inside for good because an exit was not recorded."""
import datetime as dt

from django.db import transaction
from django.utils import timezone

from smly_apps.audit.writer import record_audit
from smly_apps.gate_operations.models import Delivery
from smly_apps.visitors.models import Visit

FORGOTTEN_AFTER = dt.timedelta(hours=24)


def close_forgotten(now: dt.datetime | None = None) -> int:
    now = now or timezone.now()
    closed = 0
    for model, action in ((Visit, "visit_closed_automatically"), (Delivery, "delivery_closed_automatically")):
        old = model.objects.filter(status=model.Status.CHECKED_IN, checked_in_at__lt=now - FORGOTTEN_AFTER)
        for pk in list(old.values_list("pk", flat=True)):
            with transaction.atomic():
                row = old.select_for_update(of=("self",), no_key=True).filter(pk=pk).first()
                if row is None:
                    continue
                row.status, row.checked_out_at, row.closed_automatically = model.Status.CHECKED_OUT, now, True
                row.save(update_fields=["status", "checked_out_at", "closed_automatically", "updated_at"])
                record_audit(
                    action=action, entity=row, new_values={"checked_out_at": now},
                    organization_id=row.organization_id, society_id=row.society_id,
                )
                closed += 1
    return closed
