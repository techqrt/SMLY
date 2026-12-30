from django.db import transaction
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly_apps.accounts.notices import tell_added
from smly_apps.accounts.provisioning import find_or_create_user
from smly_apps.attendance.release import release_empty_flat
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.maintenance.models import Bill
from smly_apps.organizations.views.common import apply_changes
from smly_apps.residents.dataclasses.request import (
    AssignFlatRequest,
    CreateResidentRequest,
    LeaveFlatRequest,
    TransferFlatRequest,
)
from smly_apps.residents.models import Occupancy, Resident
from smly_apps.organizations.dates import past_date
from smly_apps.residents.occupancy import cancel_bookings, end, occupy
from smly_apps.residents.views.common import occupancy_rows, with_typed
from smly_apps.units.models import Flat
from smly_apps.units.views.common import lock_society

RESIDENT_COLUMNS = {
    "id": "residentId",
    "user_id": "userId",
    "shown_name": "name",
    "shown_phone": "phone",
    "shown_email": "email",
    "society_id": "societyId",
    "emergency_contact_name": "emergencyContactName",
    "emergency_contact_phone": "emergencyContactPhone",
    "is_active": "isActive",
    "created_at": "createdAt",
}


def find_resident(scope: TenantScope, resident_id: int) -> Resident:
    resident = Resident.objects.for_scope(scope).filter(pk=resident_id).first()
    if resident is None:
        raise Http404
    return resident


def find_flat(scope: TenantScope, flat_id: int, society_id: int | None = None) -> Flat:
    flats = Flat.objects.for_scope(scope)
    if society_id:
        flats = flats.filter(society_id=society_id)
    flat = flats.filter(pk=flat_id).first()
    if flat is None:
        raise Http404
    return flat


class ResidentView:
    data_get = "Data fetched successfully"
    data_create = "Resident added successfully"
    data_update = "Resident updated successfully"
    data_delete = "Resident removed successfully"
    data_assign = "Flat assigned successfully"
    data_transfer = "Resident transferred successfully"
    data_leave = "Flat removed successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope) -> Response:
        queryset = apply_list_params(
            with_typed(Resident.objects.for_scope(scope)).order_by("shown_name", "pk"),
            params,
            search_fields=("shown_name", "shown_contact"),
        )
        rows, meta = paginate(queryset.values(*RESIDENT_COLUMNS), params)
        data = self._with_occupancies(map_rows(rows, RESIDENT_COLUMNS, params.values), rows, params.values)
        return success_response(self.data_get, {"data": data, **meta})

    def get_extract(self, scope: TenantScope, resident_id: int) -> Response:
        return success_response(self.data_get, self._data(find_resident(scope, resident_id)))

    def create_extract(self, params: CreateResidentRequest, scope: TenantScope, actor) -> Response:
        with transaction.atomic():
            society = lock_society(scope, find_flat(scope, params.flat_id).society_id)
            flat = find_flat(scope, params.flat_id)
            start = past_date(society, params.start_date)
            user = find_or_create_user(params.identifier, params.name)
            resident, _ = Resident.objects.get_or_create(user=user, society=society)
            if params.emergency:
                self._change(resident, params.emergency, actor)
            occupy(
                resident, flat, actor,
                relation=params.relation, lives_here=params.lives_here, start_date=start,
                entered_name=params.name, entered_contact=params.identifier,
            )
        role = {"owner": "the owner of a flat", "tenant": "a tenant"}[params.relation]
        tell_added(params.identifier, society, role)
        return success_response(self.data_create, self._data(resident), status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, resident_id: int) -> Response:
        changes = dict(changes)
        flat_id = changes.pop("flat_id", None)
        stay = {name: changes.pop(name) for name in ("lives_here", "start_date") if name in changes}
        with transaction.atomic():
            resident = self._locked(scope, resident_id)
            if stay:
                self._correct(resident, flat_id, stay, actor)
            self._change(resident, changes, actor)
        return success_response(self.data_update, self._data(resident))

    @staticmethod
    def _correct(resident: Resident, flat_id: int, stay: dict, actor) -> None:
        """An owner who has moved out, or a move-in date typed wrongly."""
        occupancy = (
            resident.occupancies.filter(flat_id=flat_id, end_date__isnull=True)
            .exclude(relation=Occupancy.Relation.FAMILY)
            .select_related("resident")
            .first()
        )
        if occupancy is None:
            raise ValidationError({"flat_id": "The resident is not an owner or tenant of this flat"})
        if stay.get("lives_here") is False and occupancy.relation == Occupancy.Relation.TENANT:
            raise ValidationError({"lives_here": "A tenant lives in the flat"})
        family = occupancy.family.filter(end_date__isnull=True).select_related("resident")
        if "start_date" in stay:
            start = past_date(resident.society, stay["start_date"])
            family.filter(start_date__lt=start).update(start_date=start)
        apply_changes(
            occupancy, stay, actor, "occupancy_corrected",
            organization_id=occupancy.organization_id, society_id=occupancy.society_id,
        )
        if stay.get("lives_here") is False:
            for member in family:
                end(member, past_date(resident.society, None), actor)
            release_empty_flat(occupancy.flat_id)
            cancel_bookings(occupancy, actor)

    @staticmethod
    def _require_settled(occupancy: Occupancy, confirmed: bool) -> None:
        """Someone who leaves can no longer see the flat's bills."""
        if confirmed or occupancy.relation == Occupancy.Relation.FAMILY:
            return
        unpaid = Bill.objects.filter(flat_id=occupancy.flat_id, status__in=(Bill.Status.UNPAID, Bill.Status.PART_PAID))
        if occupancy.relation == Occupancy.Relation.TENANT:
            unpaid = unpaid.filter(period__gte=occupancy.start_date.replace(day=1))
        count = unpaid.count()
        if count:
            raise Conflict(f"This flat has unpaid bills ({count}). Send confirm=true to move them out anyway")

    def delete_extract(self, confirmed: bool, scope: TenantScope, actor, resident_id: int) -> Response:
        with transaction.atomic():
            resident = self._locked(scope, resident_id)
            on = past_date(resident.society, None)
            current = list(resident.occupancies.filter(end_date__isnull=True).select_related("resident"))
            for occupancy in current:
                self._require_settled(occupancy, confirmed)
            for occupancy in current:
                end(occupancy, on, actor)
            if resident.is_active:
                self._change(resident, {"is_active": False}, actor, "resident_removed")
        return success_response(self.data_delete)

    def assign_extract(self, params: AssignFlatRequest, scope: TenantScope, actor, resident_id: int) -> Response:
        with transaction.atomic():
            resident = self._locked(scope, resident_id)
            flat = find_flat(scope, params.flat_id, resident.society_id)
            occupy(
                resident, flat, actor,
                relation=params.relation, lives_here=params.lives_here,
                start_date=past_date(resident.society, params.start_date),
            )
        return success_response(self.data_assign, self._data(resident))

    def transfer_extract(
        self, params: TransferFlatRequest, scope: TenantScope, actor, resident_id: int
    ) -> Response:
        with transaction.atomic():
            resident = self._locked(scope, resident_id)
            flat = find_flat(scope, params.flat_id, resident.society_id)
            old = (
                resident.occupancies.filter(flat_id=params.from_flat_id, end_date__isnull=True)
                .exclude(relation=Occupancy.Relation.FAMILY)
                .select_related("resident")
                .first()
            )
            if old is None:
                raise ValidationError({"from_flat_id": "The resident is not an owner or tenant of this flat"})
            on = past_date(resident.society, params.date, "date")
            if on < old.start_date:
                raise ValidationError({"date": "The date is before the resident moved in"})
            self._require_settled(old, params.confirm)
            self._move(old, flat, on, actor)
        return success_response(self.data_transfer, self._data(resident))

    def leave_extract(self, params: LeaveFlatRequest, scope: TenantScope, actor, resident_id: int) -> Response:
        with transaction.atomic():
            resident = self._locked(scope, resident_id)
            occupancy = (
                resident.occupancies.filter(flat_id=params.flat_id, end_date__isnull=True)
                .select_related("resident")
                .first()
            )
            if occupancy is None:
                raise ValidationError({"flat_id": "The resident is not in this flat"})
            on = past_date(resident.society, params.date, "date")
            if on < occupancy.start_date:
                raise ValidationError({"date": "The date is before the resident moved in"})
            self._require_settled(occupancy, params.confirm)
            end(occupancy, on, actor)
        return success_response(self.data_leave, self._data(resident))

    @staticmethod
    def _move(old: Occupancy, flat: Flat, on, actor) -> None:
        """Ends the old occupancy, then starts it again in the new flat, family included."""
        family = list(old.family.filter(end_date__isnull=True).select_related("resident"))
        end(old, on, actor)
        new = occupy(
            old.resident, flat, actor,
            relation=old.relation, lives_here=old.lives_here, start_date=old.end_date,
        )
        for member in family:
            occupy(
                member.resident, flat, actor,
                relation=member.relation,
                sponsor=new,
                start_date=max(on, member.start_date),
                can_approve_visitors=member.can_approve_visitors,
                can_pay_bills=member.can_pay_bills,
            )

    @staticmethod
    def _locked(scope: TenantScope, resident_id: int) -> Resident:
        lock_society(scope, find_resident(scope, resident_id).society_id)
        return find_resident(scope, resident_id)

    def _data(self, resident: Resident) -> dict:
        rows = list(with_typed(Resident.objects.filter(pk=resident.pk)).values(*RESIDENT_COLUMNS))
        return self._with_occupancies(map_rows(rows, RESIDENT_COLUMNS), rows)[0]

    @staticmethod
    def _with_occupancies(data: list, rows: list, values: str = "") -> list:
        """Adds each resident's current occupancies. Skipped when the caller picked columns."""
        if values:
            return data
        current = Occupancy.objects.filter(
            resident_id__in=[row["id"] for row in rows], end_date__isnull=True
        ).order_by("pk")
        grouped: dict = {}
        for occupancy in occupancy_rows(current):
            grouped.setdefault(occupancy["residentId"], []).append(occupancy)
        return [{**item, "occupancies": grouped.get(row["id"], [])} for item, row in zip(data, rows)]

    @staticmethod
    def _change(resident: Resident, changes: dict, actor, action: str = "resident_updated") -> None:
        apply_changes(
            resident, changes, actor, action,
            organization_id=resident.organization_id, society_id=resident.society_id,
        )
