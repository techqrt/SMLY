"""Moves old gate records to the archive database.

One record at a time: it is locked here, copied there, and removed here only once the copy
can be read back. Stopping halfway leaves at worst a copy of a record that is still live,
which the next run overwrites and then removes.
"""
import datetime as dt
import json

from django.conf import settings
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.utils import timezone

from smly_apps.archive.models import ArchivedRecord
from smly_apps.gate_operations.models import Delivery, VehicleEntry
from smly_apps.visitors.closing import close_forgotten
from smly_apps.visitors.models import Visit

Kind = ArchivedRecord.Kind


def _file(label: str, stored, content_type: str = "") -> dict:
    suffix = stored.name.rsplit(".", 1)[-1]
    guessed = {"png": "image/png", "pdf": "application/pdf"}.get(suffix, "image/jpeg")
    return {"type": label, "path": stored.name, "contentType": content_type or guessed}


def _visit(row: Visit) -> dict:
    files = [_file("photo", row.photo)] if row.photo and not row.photo_hidden_at else []
    documents = list(row.documents.order_by("pk"))
    files += [_file("document", d.file, d.content_type) for d in documents if not d.hidden_at]
    return {"name": row.name, "phone": row.phone, "files": files, "related": documents}


def _delivery(row: Delivery) -> dict:
    return {"name": row.person, "phone": row.phone, "files": [], "related": []}


def _vehicle(row: VehicleEntry) -> dict:
    files = [_file("photo", row.photo)] if row.photo else []
    return {"name": row.driver, "plate": row.plate, "files": files, "related": []}


def _details(row) -> dict:
    """Every stored column, and the names behind the account columns."""
    left_out = ("photo", "idempotency_key", "request_hash")
    data = {f.attname: getattr(row, f.attname) for f in row._meta.concrete_fields if f.name not in left_out}
    for name in ("registered_by", "decided_by", "received_by", "moved_by"):
        user = getattr(row, name, None)
        if user is not None:
            data[f"{name}_name"] = user.name
    return json.loads(json.dumps(data, cls=DjangoJSONEncoder))


def _move(model, kind: str, describe, pk: int) -> bool:
    with transaction.atomic():
        row = model.objects.select_for_update(of=("self",), no_key=True).filter(pk=pk).first()
        if row is None:
            return False
        found = describe(row)
        related = found.pop("related")
        ArchivedRecord.objects.update_or_create(
            kind=kind,
            source_id=row.pk,
            defaults={
                "organization_id": row.organization_id,
                "society_id": row.society_id,
                "flat_number": row.flat.number,
                "building_name": row.flat.building.name,
                "occurred_at": row.created_at,
                "details": _details(row),
                **found,
            },
        )
        if not ArchivedRecord.objects.filter(kind=kind, source_id=row.pk).exists():
            return False
        for child in related:
            child.delete()
        row.delete()
    return True


def archive_old(now: dt.datetime | None = None) -> dict:
    close_forgotten(now)
    cutoff = (now or timezone.now()) - dt.timedelta(days=settings.ARCHIVE_AFTER_DAYS)
    old = {"created_at__lt": cutoff}
    # Whoever is inside, and whatever still waits at the gate, stays. Vehicles go before their visits.
    plans = (
        (VehicleEntry, Kind.VEHICLE, _vehicle,
         VehicleEntry.objects.filter(**old).exclude(checked_in_at__isnull=False, checked_out_at__isnull=True)),
        (Delivery, Kind.DELIVERY, _delivery,
         Delivery.objects.filter(**old).exclude(status=Delivery.Status.CHECKED_IN)
         .exclude(status=Delivery.Status.LEFT_AT_GATE, received_at__isnull=True)),
        (Visit, Kind.VISIT, _visit,
         Visit.objects.filter(**old).exclude(status=Visit.Status.CHECKED_IN)
         # A visit a remaining vehicle points at stays until that vehicle has gone.
         .exclude(pk__in=VehicleEntry.objects.filter(visit__isnull=False).values("visit_id"))),
    )
    moved = {}
    for model, kind, describe, queryset in plans:
        # Read only now: the vehicles moved above no longer hold their visits back.
        ids = list(queryset.order_by("pk").values_list("pk", flat=True))
        moved[str(kind)] = sum(_move(model, kind, describe, pk) for pk in ids)
    return moved
