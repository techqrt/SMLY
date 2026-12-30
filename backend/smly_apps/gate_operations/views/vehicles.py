"""Vehicles at the gate, with the photo of the number plate."""
from django.core.files.uploadedfile import UploadedFile
from django.db import IntegrityError, transaction
from django.http import Http404
from django.utils import timezone
from rest_framework import status

from smly.constants import Constants
from smly_apps.common.exceptions import Conflict
from smly_apps.common.files import IMAGES, check_upload
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.gate_operations.dataclasses.request import CreateVehicleRequest
from smly_apps.gate_operations.models import VehicleEntry
from smly_apps.gate_operations.views.common import (
    COMMON,
    GateRecords,
    announce,
    find_flat,
    find_gate,
    reachable,
)
from smly_apps.gate_operations.views.resident_vehicles import valid_passes
from smly_apps.visitors.models import Visit
from smly_apps.units.views.common import lock_society
from smly_apps.visitors.expiry import lapsed, require_current
from smly_apps.visitors.views.common import audit, earlier_entry, request_digest, signed_link, stored_name
from smly_apps.visitors.views.invitations import require_pass

ADMITTED = (Visit.Status.APPROVED, Visit.Status.CHECKED_IN)


Status = VehicleEntry.Status


def _answer_of(visit: Visit) -> dict:
    return {"status": Status.APPROVED, "decided_by_id": visit.decided_by_id, "decided_at": visit.decided_at}


class VehicleView(GateRecords):
    model = VehicleEntry
    columns = {
        "id": "vehicleId",
        **COMMON,
        "gate_id": "gateId",
        "visit_id": "visitId",
        "plate": "plate",
        "vehicle_type": "vehicleType",
        "driver": "driver",
        "status": "status",
        "decided_at": "decidedAt",
        "resident_vehicle_id": "residentVehicleId",
        "checked_in_at": "checkedInAt",
        "checked_out_at": "checkedOutAt",
    }
    staff_columns = {"registered_by__name": "registeredBy", "decided_by__name": "decidedBy"}
    search_fields = ("plate", "driver", "flat__number")
    data_create = "Vehicle registered"
    data_in = "Entry recorded"
    data_out = "Exit recorded"
    data_photo = "Photo saved"
    data_link = "Link created"
    data_approve = "Vehicle approved"
    data_reject = "Vehicle rejected"
    kind = "vehicle"
    already_decided = Constants.vehicle_decided
    entry_field = "checked_in_at"

    def check_undecided(self, row) -> None:
        if row.visit_id:
            raise Conflict(Constants.vehicle_follows_visit)
        super().check_undecided(row)

    def create_extract(self, params: CreateVehicleRequest, key: str, scope: TenantScope, actor):
        flat = find_flat(scope, params.flat_id)
        digest = request_digest(key, params)
        with transaction.atomic():
            lock_society(scope, flat.society_id)
            earlier = earlier_entry(VehicleEntry, flat.society, actor, key, digest)
            if earlier:
                return success_response(self.data_repeat, self.data(actor, earlier.pk))
            values = {
                "society": flat.society, "flat": flat, "gate": find_gate(flat.society_id, params.gate_id),
                "plate": params.plate, "vehicle_type": params.vehicle_type, "driver": params.driver,
                "registered_by": actor, "idempotency_key": key, "request_hash": digest if key else "",
            }
            users, approval, body = [], False, ""
            if params.visit_id:
                # A visitor's vehicle goes by the answer to the visit.
                visit = Visit.objects.filter(pk=params.visit_id, flat=flat).first()
                if visit is None:
                    raise Http404
                values["visit"] = visit
                if visit.status in ADMITTED:
                    values.update(_answer_of(visit))
            else:
                users = reachable(flat)
                own = valid_passes().filter(flat=flat, plate=params.plate).first()
                if own:
                    values.update(
                        resident_vehicle=own, status=Status.APPROVED, decided_by=own.added_by,
                        decided_at=timezone.now(),
                    )
                    body = f"Your vehicle {params.plate} is at the gate"
                else:
                    approval = True
                    body = f"Vehicle {params.plate} for flat {flat.number} needs your approval"
            row = VehicleEntry.objects.create(**values)
            audit("vehicle_registered", row, actor, {"flat_id": flat.pk, "plate": row.plate})
            announce("vehicle_registered", row, "vehicleId", users, body, approval=approval)
        return success_response(self.data_create, self.data(actor, row.pk), status.HTTP_201_CREATED)

    def move_extract(self, scope: TenantScope, actor, pk: int, entering: bool):
        try:
            with transaction.atomic():
                row = self.locked(VehicleEntry.objects.for_scope(scope), pk)
                if entering:
                    if row.checked_in_at:
                        raise Conflict(Constants.vehicle_wrong_state)
                    self._admit(row)
                    row.checked_in_at = timezone.now()
                else:
                    if not row.checked_in_at or row.checked_out_at:
                        raise Conflict(Constants.vehicle_wrong_state)
                    row.checked_out_at = timezone.now()
                row.save()
                event = "vehicle_checked_in" if entering else "vehicle_checked_out"
                audit(event, row, actor, {"plate": row.plate})
                announce(event, row, "vehicleId")
        except IntegrityError:
            raise Conflict(Constants.vehicle_inside) from None
        return success_response(self.data_in if entering else self.data_out, self.data(actor, pk))

    def _admit(self, row: VehicleEntry) -> None:
        if row.status == Status.CANCELLED:
            raise Conflict(Constants.vehicle_wrong_state)
        if row.visit_id:
            visit = Visit.objects.filter(pk=row.visit_id, status__in=ADMITTED).first()
            if visit is None:
                raise Conflict(Constants.vehicle_visit_closed)
            if visit.status == Visit.Status.APPROVED:
                require_current(visit)
                require_pass(visit)
            for name, value in _answer_of(visit).items():
                setattr(row, name, value)
        elif row.status != Status.APPROVED:
            raise Conflict(Constants.gate_not_approved)
        elif lapsed(row.created_at):
            raise Conflict(Constants.request_expired)
        elif row.resident_vehicle_id and not valid_passes().filter(pk=row.resident_vehicle_id).exists():
            raise Conflict(Constants.vehicle_pass_ended)

    def add_photo_extract(self, upload: UploadedFile, scope: TenantScope, actor, pk: int):
        _, suffix, _ = check_upload(upload, IMAGES)
        with transaction.atomic():
            row = self.locked(VehicleEntry.objects.for_scope(scope), pk)
            if row.photo or row.checked_out_at:
                raise Conflict(Constants.vehicle_wrong_state)
            upload.name = stored_name(suffix)
            row.photo = upload
            row.save()
            audit("vehicle_photo_added", row, actor, {"size": upload.size})
        return success_response(self.data_photo, {"hasPhoto": True}, status.HTTP_201_CREATED)

    def photo_link_extract(self, scope: TenantScope, user, pk: int):
        row = self.visible(scope, user).filter(pk=pk).first()
        if row is None or not row.photo:
            raise Http404
        return success_response(self.data_link, signed_link("vehicle", row.pk, user))
