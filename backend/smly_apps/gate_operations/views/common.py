"""What deliveries, vehicles and material movements share: who sees them and how they read."""
from django.db import transaction
from django.db.models import Q, QuerySet
from django.http import Http404
from django.utils import timezone

from smly.constants import Constants
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.names import shown_names
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope, build_scope
from smly_apps.notifications.events import APPROVALS, VISITORS, flat_group, publish, society_group
from smly_apps.security.models import Gate
from smly_apps.units.models import Flat
from smly_apps.visitors.access import (
    approver_occupancies,
    approvers_of,
    resident_visits,
    staff_societies,
    viewer_occupancies,
)
from smly_apps.visitors.expiry import OPEN, lapsed, require_current
from smly_apps.visitors.views.common import audit

COMMON = {
    "society_id": "societyId",
    "flat_id": "flatId",
    "flat__number": "flatNumber",
    "flat__building__name": "buildingName",
    "created_at": "createdAt",
}


class GateRecords:
    """Set `model`, `columns` and `staff_columns` (names of accounts, never shown to residents).

    Records a resident answers for also set `kind`, `already_decided`, `data_approve`, `data_reject`.
    """

    model = None
    entry_field = ""
    """The column that says it has happened; blank for records that do not lapse."""
    columns: dict = {}
    staff_columns: dict = {}
    search_fields: tuple = ()
    data_get = "Data fetched successfully"
    data_cancel = "Entry cancelled"
    data_repeat = "Already registered"

    def visible(self, scope: TenantScope, user) -> QuerySet:
        own = resident_visits(viewer_occupancies(user, scope.society_ids))
        return self.model.objects.filter(Q(society_id__in=staff_societies(scope)) | own)

    def rows(self, ids: list, staff_of: frozenset, values: str = "") -> list:
        everything = {**self.columns, **self.staff_columns}
        extra = ("photo",) if hasattr(self.model, "photo") else ()
        state = ("status", "created_at", self.entry_field) if self.entry_field else ()
        named = tuple(column.removesuffix("__name") for column in self.staff_columns if column.endswith("_by__name"))
        fields = [column for column in everything if column.removesuffix("__name") not in named]
        found = {
            r["id"]: r
            for r in self.model.objects.filter(pk__in=ids).values(
                *fields, *extra, *state, *(f"{name}_id" for name in named)
            )
        }
        shown_names([row for row in found.values() if row["society_id"] in staff_of], named)
        result = []
        for pk in ids:
            row = found[pk]
            columns = everything if row["society_id"] in staff_of else self.columns
            data = map_rows([{name: row[name] for name in columns}], columns, values)[0]
            if extra and not values:
                data["hasPhoto"] = bool(row["photo"])
            if state and not values:
                data["expired"] = row["status"] in OPEN and not row[self.entry_field] and lapsed(row["created_at"])
            result.append(data)
        return result

    def data(self, user, pk: int) -> dict:
        return self.rows([pk], staff_societies(build_scope(user)))[0]

    def get_all_extract(self, params: GetAll, scope: TenantScope, user):
        queryset = apply_list_params(
            self.visible(scope, user).order_by("-created_at", "-pk"), params, search_fields=self.search_fields
        )
        ids, meta = paginate(queryset.values_list("pk", flat=True), params)
        data = self.rows(ids, staff_societies(scope), params.values)
        return success_response(self.data_get, {"data": data, **meta})

    def get_extract(self, scope: TenantScope, user, pk: int):
        if not self.visible(scope, user).filter(pk=pk).exists():
            raise Http404
        return success_response(self.data_get, self.data(user, pk))

    def check_undecided(self, row) -> None:
        if row.status != self.model.Status.PENDING:
            raise Conflict(self.already_decided)

    def decide_extract(self, scope: TenantScope, actor, pk: int, approve: bool):
        """By a resident of the flat. There is no staff override."""
        own = resident_visits(approver_occupancies(actor, scope.society_ids))
        with transaction.atomic():
            row = self.locked(self.model.objects.filter(own), pk)
            self.check_undecided(row)
            require_current(row)
            answer = "approved" if approve else "rejected"
            row.status = self.model.Status(answer)
            row.decided_by, row.decided_at = actor, timezone.now()
            row.save()
            event = f"{self.kind}_{answer}"
            audit(event, row, actor, {"status": row.status})
            body = f"{self.kind.title()} {answer}"
            announce(event, row, f"{self.kind}Id", [row.registered_by_id], body, approval=True)
        return success_response(self.data_approve if approve else self.data_reject, self.data(actor, pk))

    def cancel_extract(self, scope: TenantScope, actor, pk: int):
        """The gate takes back a wrong entry, before anything has happened."""
        with transaction.atomic():
            row = self.locked(self.model.objects.for_scope(scope), pk)
            if row.status not in OPEN or getattr(row, self.entry_field):
                raise Conflict(Constants.cannot_cancel)
            row.status = self.model.Status.CANCELLED
            row.save()
            audit(f"{self.kind}_cancelled", row, actor, {"status": row.status})
            announce(f"{self.kind}_cancelled", row, f"{self.kind}Id", approval=True)
        return success_response(self.data_cancel, self.data(actor, pk))

    def locked(self, queryset: QuerySet, pk: int):
        row = queryset.select_for_update(of=("self",), no_key=True).select_related("flat").filter(pk=pk).first()
        if row is None:
            raise Http404
        return row


def find_flat(scope: TenantScope, flat_id: int) -> Flat:
    flat = (
        Flat.objects.select_related("society__organization")
        .filter(pk=flat_id, society_id__in=scope.society_ids, is_active=True)
        .first()
    )
    if flat is None:
        raise Http404
    return flat


def reachable(flat: Flat) -> list:
    """Who can answer for the flat. Without anyone, nothing can be recorded for it."""
    users = approvers_of(flat.pk)
    if not users:
        raise Conflict(Constants.flat_unreachable)
    return users


def find_gate(society_id: int, gate_id: int | None) -> Gate | None:
    if not gate_id:
        return None
    gate = Gate.objects.filter(pk=gate_id, society_id=society_id).first()
    if gate is None:
        raise Http404
    if not gate.is_active:
        raise Conflict(Constants.gate_inactive)
    return gate


def announce(event: str, row, key: str, users: list = (), body: str = "", approval: bool = False) -> None:
    groups = [society_group(row.society_id, VISITORS), flat_group(row.flat_id, VISITORS)]
    if approval:
        groups += [society_group(row.society_id, APPROVALS), flat_group(row.flat_id, APPROVALS)]
    data = {key: row.pk, "societyId": row.society_id, "flatId": row.flat_id}
    required = approval and event.endswith("_registered")
    publish(event, data, groups, users=users, title="Gate", body=body, required=required)
