"""Residents' own vehicles. A registration counts only while whoever added it still answers for the flat."""
from django.db import IntegrityError, transaction
from django.db.models import Exists, OuterRef, Q, QuerySet
from django.http import Http404
from django.utils import timezone
from rest_framework import status

from smly.constants import Constants
from smly_apps.common.exceptions import Conflict
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.gate_operations.dataclasses.request import CreateResidentVehicleRequest
from smly_apps.gate_operations.models import ResidentVehicle
from smly_apps.gate_operations.views.common import COMMON, GateRecords
from smly_apps.notifications.events import publish
from smly_apps.residents.models import Occupancy
from smly_apps.units.views.common import lock_society
from smly_apps.visitors.access import (
    APPROVERS,
    approver_occupancies,
    approvers_of,
    staff_societies,
    viewer_occupancies,
)
from smly_apps.visitors.views.common import audit


def valid_passes() -> QuerySet:
    adder = Occupancy.objects.filter(
        APPROVERS, flat_id=OuterRef("flat_id"), resident__user_id=OuterRef("added_by_id"),
        end_date__isnull=True, resident__is_active=True, resident__user__is_active=True,
    )
    return ResidentVehicle.objects.filter(Exists(adder), removed_at__isnull=True)


class ResidentVehicleView(GateRecords):
    model = ResidentVehicle
    columns = {"id": "residentVehicleId", **COMMON, "plate": "plate", "vehicle_type": "vehicleType"}
    staff_columns = {"added_by__name": "addedBy"}
    search_fields = ("plate", "flat__number")
    data_create = "Vehicle added"
    data_remove = "Vehicle removed"

    def visible(self, scope: TenantScope, user) -> QuerySet:
        # The flat's vehicles as they are now, also those added before this person moved in.
        flats = viewer_occupancies(user, scope.society_ids).values("flat_id")
        return valid_passes().filter(Q(society_id__in=staff_societies(scope)) | Q(flat_id__in=flats))

    def create_extract(self, params: CreateResidentVehicleRequest, scope: TenantScope, actor):
        mine = (
            approver_occupancies(actor, scope.society_ids)
            .select_related("flat__society__organization")
            .filter(flat_id=params.flat_id)
            .first()
        )
        if mine is None:
            raise Http404
        flat = mine.flat
        try:
            with transaction.atomic():
                lock_society(scope, flat.society_id)
                elsewhere = valid_passes().filter(society_id=flat.society_id, plate=params.plate)
                if elsewhere.exclude(flat=flat).exclude(added_by=actor).exists():
                    raise Conflict(Constants.vehicle_other_flat)
                # A registration left by someone who has moved out must not block this one.
                stale = ResidentVehicle.objects.filter(flat=flat, plate=params.plate, removed_at__isnull=True)
                stale.exclude(pk__in=valid_passes().values("pk")).update(removed_at=timezone.now())
                row = ResidentVehicle.objects.create(
                    society=flat.society, flat=flat, plate=params.plate,
                    vehicle_type=params.vehicle_type, added_by=actor,
                )
                audit("resident_vehicle_added", row, actor, {"flat_id": flat.pk, "plate": row.plate})
        except IntegrityError:
            raise Conflict(Constants.vehicle_already_added) from None
        return success_response(self.data_create, self.data(actor, row.pk), status.HTTP_201_CREATED)

    def changeable(self, scope: TenantScope, actor) -> QuerySet:
        """The registrations the caller may change or remove."""
        flats = approver_occupancies(actor, scope.society_ids).values("flat_id")
        return valid_passes().filter(flat_id__in=flats)

    def remove_extract(self, scope: TenantScope, actor, pk: int):
        with transaction.atomic():
            row = self.locked(self.changeable(scope, actor), pk)
            row.removed_by, row.removed_at = actor, timezone.now()
            row.save()
            audit("resident_vehicle_removed", row, actor, {"plate": row.plate})
            owners = approvers_of(row.flat_id)
            if actor.pk not in owners:
                publish(
                    "vehicle_registration_removed",
                    {"residentVehicleId": row.pk, "societyId": row.society_id, "flatId": row.flat_id},
                    [], users=owners, title="Vehicle removed",
                    body=f"{row.plate} is no longer registered to flat {row.flat.number}",
                )
        return success_response(self.data_remove, {"residentVehicleId": row.pk})
