"""Domestic workers: their one profile, the flats they serve, and the gate."""
import unicodedata

from django.db import transaction
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import PermissionDenied, ValidationError

from smly_apps.attendance.access import (
    WORKERS,
    managed,
    open_societies,
    own_flats,
    recorded,
    visible_workers,
)
from smly_apps.attendance.models import DomesticWorker, WorkerEntry, WorkerFlat
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.notifications.events import publish
from smly_apps.organizations.dates import local_time
from smly_apps.organizations.views.common import apply_changes
from smly_apps.residents.models import Occupancy
from smly_apps.units.models import Flat
from smly_apps.units.views.common import lock_society

COLUMNS = {"id": "workerId", "society_id": "societyId", "name": "name", "phone": "phone", "kind": "kind"}
EXTRA = ("photo", "blocked_at")
ENTRY_COLUMNS = {"id": "entryId", "worker_id": "workerId", "in_at": "inAt", "out_at": "outAt"}


def audit(action: str, worker: DomesticWorker, actor, values: dict | None = None) -> None:
    record_audit(
        action=action, entity=worker, actor=actor, new_values=values,
        organization_id=worker.organization_id, society_id=worker.society_id,
    )


def _plain(name: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", name).split()).casefold()


def left_at(entry, given, society):
    """When they left: now, or the real time given for an entry nobody closed."""
    now = timezone.now()
    when = local_time(given, society) or now
    if not entry.in_at <= when <= now:
        raise ValidationError({"out_at": "Give a time after they came in and not in the future"})
    return when


def _flat_name(flat: Flat) -> str:
    return f"{flat.wing.name if flat.wing else flat.building.name}-{flat.number}"


class WorkerView:
    data_get = "Data fetched successfully"
    data_add = "Worker added successfully"
    data_remove = "Worker removed from the flat"
    data_block = "Worker blocked"
    data_unblock = "Worker unblocked"
    data_in = "Checked in"
    data_out = "Checked out"
    data_edit = "Worker updated"

    def edit_extract(self, changes: dict, scope: TenantScope, actor, worker_id: int):
        with transaction.atomic():
            allowed = open_societies(managed(scope), WORKERS)
            worker = self._locked(DomesticWorker.objects.filter(society_id__in=allowed), worker_id)
            apply_changes(
                worker, changes, actor, "worker_updated",
                organization_id=worker.organization_id, society_id=worker.society_id,
            )
        return success_response(self.data_edit, self._data(worker, scope, actor))

    def get_all_extract(self, params: GetAll, scope: TenantScope, user):
        queryset = apply_list_params(
            visible_workers(scope, user).order_by("name", "pk"), params, search_fields=("name", "phone")
        )
        found, meta = paginate(queryset.values(*COLUMNS, *EXTRA), params)
        found = list(found)
        data = map_rows(found, COLUMNS, params.values)
        if not params.values:
            self._complete(found, data, scope, user)
        return success_response(self.data_get, {"data": data, **meta})

    def add_extract(self, params: dict, scope: TenantScope, actor):
        flats = own_flats(scope, actor)
        flat_id = params["flat_id"]
        flat = Flat.objects.filter(pk=flat_id).first()
        if flat is None or not (flat.society_id in managed(scope) or flat_id in flats):
            raise Http404
        open_societies({flat.society_id}, WORKERS)
        with transaction.atomic():
            # The lock makes two flats adding the same phone at once share one profile.
            society = lock_society(scope, flat.society_id)
            worker = DomesticWorker.objects.filter(society=society, phone=params["phone"]).first()
            if worker is None:
                worker = DomesticWorker.objects.create(
                    society=society, name=params["name"], phone=params["phone"], kind=params["kind"]
                )
            elif _plain(worker.name) != _plain(params["name"]):
                # A phone number alone must not show who it belongs to, or join a flat to a stranger.
                raise Conflict("This phone number is registered under another name. Check both, or ask your admin")
            if WorkerFlat.objects.filter(worker=worker, flat=flat, ended_at__isnull=True).exists():
                raise Conflict("This worker is already added to the flat")
            WorkerFlat.objects.create(society=society, worker=worker, flat=flat, added_by=actor)
            audit("worker_added", worker, actor, {"flat_id": flat.pk})
        return success_response(self.data_add, self._data(worker, scope, actor), status.HTTP_201_CREATED)

    def remove_extract(self, params: dict, scope: TenantScope, actor, worker_id: int):
        with transaction.atomic():
            worker = self._locked(visible_workers(scope, actor), worker_id)
            link = self._link(worker, scope, actor, params["flat_id"])
            link.ended_at = timezone.now()
            link.save(update_fields=["ended_at", "updated_at"])
            audit("worker_removed", worker, actor, {"flat_id": link.flat_id})
        # The caller may no longer see the worker, so only the ids are returned.
        return success_response(self.data_remove, {"workerId": worker.pk, "flatId": link.flat_id})

    def block_extract(self, params: dict, scope: TenantScope, actor, worker_id: int, block: bool):
        flat_id = params["flat_id"]
        with transaction.atomic():
            worker = self._locked(visible_workers(scope, actor), worker_id)
            if flat_id is None:
                if worker.society_id not in managed(scope):
                    raise PermissionDenied("Give your flat_id; only an admin blocks for the whole society")
                row = worker
            else:
                row = self._link(worker, scope, actor, flat_id)
            row.blocked_at = timezone.now() if block else None
            row.save(update_fields=["blocked_at", "updated_at"])
            action = "worker_blocked" if block else "worker_unblocked"
            audit(action, worker, actor, {"flat_id": flat_id})
        return success_response(self.data_block if block else self.data_unblock, self._data(worker, scope, actor))

    def check_in_extract(self, scope: TenantScope, actor, worker_id: int):
        with transaction.atomic():
            worker = self._locked(self._at_gate(scope), worker_id)
            if worker.blocked_at:
                raise Conflict("This worker is blocked")
            links = WorkerFlat.objects.filter(worker=worker, ended_at__isnull=True)
            if not links.exists():
                raise Conflict("No flat employs this worker now")
            expecting = list(links.filter(blocked_at__isnull=True).values_list("flat_id", flat=True))
            if not expecting:
                raise Conflict("Every flat has blocked this worker")
            if WorkerEntry.objects.filter(worker=worker, out_at__isnull=True).exists():
                raise Conflict("This worker is already inside")
            row = WorkerEntry.objects.create(
                society_id=worker.society_id, organization_id=worker.organization_id, worker=worker,
                in_at=timezone.now(), checked_in_by=actor,
            )
            audit("worker_checked_in", worker, actor)
            told = Occupancy.objects.filter(
                flat_id__in=expecting, end_date__isnull=True, lives_here=True, resident__is_active=True,
                resident__user__isnull=False,
            ).values_list("resident__user_id", flat=True)
            publish(
                "worker_entered", {"societyId": worker.society_id, "workerId": worker.pk}, [],
                users=sorted(set(told)), title="Domestic worker", body=f"{worker.name} has entered."[:300],
            )
        return success_response(self.data_in, self._entry(row), status.HTTP_201_CREATED)

    def check_out_extract(self, params: dict, scope: TenantScope, actor, worker_id: int):
        with transaction.atomic():
            # Open even when the feature is switched off: someone inside must be able to leave.
            at_gate = DomesticWorker.objects.filter(society_id__in=recorded(scope) | managed(scope))
            worker = self._locked(at_gate, worker_id)
            row = WorkerEntry.objects.filter(worker=worker, out_at__isnull=True).first()
            if row is None:
                raise Conflict("This worker is not inside")
            row.out_at = left_at(row, params["out_at"], worker.society)
            row.checked_out_by = actor
            row.save(update_fields=["out_at", "checked_out_by", "updated_at"])
            audit("worker_checked_out", worker, actor, {"out_at": row.out_at.isoformat()})
        return success_response(self.data_out, self._entry(row))

    def history_extract(self, params: GetAll, scope: TenantScope, user, worker_id: int):
        worker = visible_workers(scope, user).filter(pk=worker_id).first()
        if worker is None:
            raise Http404
        entries = WorkerEntry.objects.filter(worker=worker)
        if worker.society_id not in managed(scope):
            # A flat sees the visits made since it took the worker on, not earlier households'.
            link = (
                WorkerFlat.objects.filter(worker=worker, flat_id__in=own_flats(scope, user), ended_at__isnull=True)
                .order_by("created_at").first()
            )
            if link is None:
                raise Http404
            entries = entries.filter(in_at__gte=link.created_at)
        queryset = apply_list_params(entries.order_by("-in_at", "-pk"), params, date_field="in_at__date")
        found, meta = paginate(queryset.values(*ENTRY_COLUMNS), params)
        return success_response(self.data_get, {"data": map_rows(found, ENTRY_COLUMNS, params.values), **meta})

    @staticmethod
    def _at_gate(scope: TenantScope):
        societies = open_societies(recorded(scope), WORKERS)
        return DomesticWorker.objects.filter(society_id__in=societies)

    @staticmethod
    def _locked(queryset, worker_id: int) -> DomesticWorker:
        found = queryset.filter(pk=worker_id).values("pk")
        worker = DomesticWorker.objects.select_for_update(no_key=True).filter(pk__in=found).first()
        if worker is None:
            raise Http404
        return worker

    @staticmethod
    def _link(worker: DomesticWorker, scope: TenantScope, user, flat_id: int) -> WorkerFlat:
        if worker.society_id not in managed(scope) and flat_id not in own_flats(scope, user):
            raise Http404
        link = WorkerFlat.objects.filter(worker=worker, flat_id=flat_id, ended_at__isnull=True).first()
        if link is None:
            raise Http404
        return link

    @staticmethod
    def _entry(row: WorkerEntry) -> dict:
        return map_rows(list(WorkerEntry.objects.filter(pk=row.pk).values(*ENTRY_COLUMNS)), ENTRY_COLUMNS)[0]

    def _data(self, worker: DomesticWorker, scope: TenantScope, user) -> dict:
        found = list(DomesticWorker.objects.filter(pk=worker.pk).values(*COLUMNS, *EXTRA))
        data = map_rows(found, COLUMNS)
        self._complete(found, data, scope, user)
        return data[0]

    @staticmethod
    def _complete(found: list, data: list, scope: TenantScope, user) -> None:
        """Adds what needs other tables. A resident sees only their own flats of a worker."""
        ids = [row["id"] for row in found]
        staff_side = managed(scope) | recorded(scope)
        mine = own_flats(scope, user)
        flats: dict = {}
        links = WorkerFlat.objects.filter(worker_id__in=ids, ended_at__isnull=True).select_related(
            "flat__wing", "flat__building"
        )
        for link in links.order_by("pk"):
            if link.society_id in staff_side or link.flat_id in mine:
                flats.setdefault(link.worker_id, []).append(
                    {"flatId": link.flat_id, "flat": _flat_name(link.flat), "blocked": bool(link.blocked_at)}
                )
        inside = set(
            WorkerEntry.objects.filter(worker_id__in=ids, out_at__isnull=True).values_list("worker_id", flat=True)
        )
        for row, item in zip(found, data):
            item["hasPhoto"], item["blocked"] = bool(row["photo"]), bool(row["blocked_at"])
            item["inside"], item["flats"] = row["id"] in inside, flats.get(row["id"], [])
