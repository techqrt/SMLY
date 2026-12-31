from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from smly_apps.common.tenancy import SocietyScopedModel


class ParkingSlot(SocietyScopedModel):
    class Type(models.TextChoices):
        CAR = "car"
        BIKE = "bike"

    number = models.CharField(max_length=20)
    slot_type = models.CharField(max_length=5, choices=Type.choices)
    place = models.CharField(max_length=100, blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "parking_slots"
        constraints = [models.UniqueConstraint("society", Lower("number"), name="parking_slots_number")]


def fits(vehicle_type: str, slot_type: str) -> bool:
    """A bike goes on a bike slot and nothing else does."""
    return (vehicle_type == ParkingSlot.Type.BIKE) == (slot_type == ParkingSlot.Type.BIKE)


class ParkingAllocation(SocietyScopedModel):
    """Which flat holds a slot. It goes with the flat, not with the people living there."""

    slot = models.ForeignKey(ParkingSlot, on_delete=models.PROTECT, related_name="+")
    flat = models.ForeignKey("units.Flat", on_delete=models.PROTECT, related_name="+")
    vehicle = models.ForeignKey(
        "gate_operations.ResidentVehicle", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    starts_on = models.DateField()
    allocated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    ended_at = models.DateTimeField(null=True, blank=True)
    ended_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )

    class Meta:
        db_table = "parking_allocations"
        constraints = [
            models.UniqueConstraint(
                fields=["slot"], condition=Q(ended_at__isnull=True), name="parking_one_holder_per_slot"
            )
        ]
