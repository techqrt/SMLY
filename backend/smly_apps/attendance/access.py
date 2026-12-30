"""Who sees which workers, and the two switches a society admin controls."""
from django.db.models import Q, QuerySet

from smly_apps.access.permission_registry import Perm
from smly_apps.attendance.models import DomesticWorker, WorkerFlat
from smly_apps.common.exceptions import Conflict
from smly_apps.common.tenancy import TenantScope
from smly_apps.organizations.models import Society
from smly_apps.organizations.settings_registry import effective_settings
from smly_apps.residents.access import current_occupancies

STAFF = "staff_attendance"
WORKERS = "domestic_workers"
OFF = {STAFF: "Staff attendance is switched off for this society",
       WORKERS: "Domestic workers are switched off for this society"}


def managed(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.attendance_manage,)).society_ids


def recorded(scope: TenantScope) -> frozenset:
    return scope.restrict_to_permissions((Perm.attendance_record,)).society_ids


def own_flats(scope: TenantScope, user) -> dict:
    """{flat_id: society_id} of the flats the caller lives in."""
    living = current_occupancies(user, scope.society_ids).filter(lives_here=True)
    return dict(living.values_list("flat_id", "society_id"))


def open_societies(society_ids, switch: str) -> set:
    """Those with the feature on. Refuses when the caller has societies and none has it."""
    found = Society.objects.filter(pk__in=society_ids).select_related("organization")
    on = {s.pk for s in found if effective_settings(s.organization.settings, s.settings)[switch]}
    if society_ids and not on:
        raise Conflict(OFF[switch])
    return on


def visible_workers(scope: TenantScope, user) -> QuerySet:
    flats = own_flats(scope, user)
    staff_side = managed(scope) | recorded(scope)
    open_ids = open_societies(staff_side | frozenset(flats.values()), WORKERS)
    employed = WorkerFlat.objects.filter(flat_id__in=flats, ended_at__isnull=True)
    return DomesticWorker.objects.filter(
        Q(society_id__in=staff_side) | Q(pk__in=employed.values("worker_id")), society_id__in=open_ids
    )
