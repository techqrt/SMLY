"""The same registrations as the gate's resident vehicles. An admin may correct or remove one, but
only a resident of the flat adds one: it lets the vehicle in without asking."""
from django.db import transaction
from django.db.models import Q, QuerySet
from django.http import Http404

from smly.constants import Constants
from smly_apps.common.exceptions import Conflict

from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.gate_operations.views.resident_vehicles import ResidentVehicleView, valid_passes
from smly_apps.parking.access import full_societies, managed_societies
from smly_apps.parking.models import ParkingAllocation, fits
from smly_apps.units.views.common import lock_society
from smly_apps.visitors.views.common import audit


class ParkingVehicleView(ResidentVehicleView):
    data_update = "Vehicle updated"

    def visible(self, scope: TenantScope, user) -> QuerySet:
        by_parking = valid_passes().filter(society_id__in=full_societies(scope))
        return super().visible(scope, user) | by_parking

    def changeable(self, scope: TenantScope, actor) -> QuerySet:
        own = super().changeable(scope, actor)
        return valid_passes().filter(Q(society_id__in=managed_societies(scope)) | Q(pk__in=own.values("pk")))

    def update_extract(self, changes: dict, scope: TenantScope, actor, pk: int):
        with transaction.atomic():
            found = self.changeable(scope, actor).filter(pk=pk).first()
            if found is None:
                raise Http404
            lock_society(scope, found.society_id)  # an allocation holds this lock too
            row = self.locked(self.changeable(scope, actor), pk)
            held = ParkingAllocation.objects.filter(vehicle=row, ended_at__isnull=True).select_related("slot")
            if any(not fits(changes["vehicle_type"], item.slot.slot_type) for item in held):
                raise Conflict(Constants.vehicle_slot_type)
            row.vehicle_type = changes["vehicle_type"]
            row.save(update_fields=["vehicle_type", "updated_at"])
            audit("resident_vehicle_updated", row, actor, {"vehicle_type": row.vehicle_type})
        return success_response(self.data_update, self.data(actor, row.pk))
