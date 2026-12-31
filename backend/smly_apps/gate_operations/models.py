from django.conf import settings
from django.db import models
from django.db.models import Q

from smly_apps.common.tenancy import SocietyScopedModel


def _user(**kwargs) -> models.ForeignKey:
    return models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", **kwargs)


def _flat() -> models.ForeignKey:
    return models.ForeignKey("units.Flat", on_delete=models.PROTECT, related_name="+")


def _gate() -> models.ForeignKey:
    return models.ForeignKey("security.Gate", on_delete=models.PROTECT, null=True, blank=True, related_name="+")


def vehicle_path(row: "VehicleEntry", filename: str) -> str:
    return f"vehicles/{row.society_id}/{filename}"


class ResidentVehicle(SocietyScopedModel):
    """A resident's own car or bike, added once. It enters without asking each time."""

    class Type(models.TextChoices):
        CAR = "car"
        BIKE = "bike"
        AUTO = "auto"
        TRUCK = "truck"
        OTHER = "other"

    flat = _flat()
    plate = models.CharField(max_length=20)
    vehicle_type = models.CharField(max_length=10, choices=Type.choices)
    added_by = _user()
    removed_by = _user(null=True, blank=True)
    removed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "resident_vehicles"
        constraints = [
            models.UniqueConstraint(
                fields=["flat", "plate"], condition=Q(removed_at__isnull=True), name="resident_vehicles_once"
            )
        ]


class Delivery(SocietyScopedModel):
    class Kind(models.TextChoices):
        FOOD = "food"
        COURIER = "courier"
        PARCEL = "parcel"

    class Status(models.TextChoices):
        PENDING = "pending"
        APPROVED = "approved"
        REJECTED = "rejected"
        CHECKED_IN = "checked_in"
        CHECKED_OUT = "checked_out"
        LEFT_AT_GATE = "left_at_gate"
        CANCELLED = "cancelled"

    flat = _flat()
    gate = _gate()
    kind = models.CharField(max_length=10, choices=Kind.choices)
    company = models.CharField(max_length=100, blank=True, default="")
    person = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, blank=True, default="")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.PENDING)
    decided_by = _user(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    checked_in_at = models.DateTimeField(null=True, blank=True)
    checked_out_at = models.DateTimeField(null=True, blank=True)
    registered_by = _user()
    left_at_gate_at = models.DateTimeField(null=True, blank=True)
    received_by = _user(null=True, blank=True)
    received_at = models.DateTimeField(null=True, blank=True)
    collected_by = models.CharField(max_length=150, blank=True, default="")
    """Who took the parcel, as typed or as the society knows them."""
    closed_automatically = models.BooleanField(default=False)
    idempotency_key = models.CharField(max_length=80, blank=True, default="")
    request_hash = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        db_table = "deliveries"
        constraints = [
            models.UniqueConstraint(
                fields=["society", "registered_by", "idempotency_key"], condition=~Q(idempotency_key=""),
                name="deliveries_key_unique",
            )
        ]
        indexes = [models.Index(fields=["flat", "created_at"], name="deliveries_flat_created")]


class VehicleEntry(SocietyScopedModel):
    Type = ResidentVehicle.Type

    class Status(models.TextChoices):
        """The flat's answer. Entry and exit are the two times."""

        PENDING = "pending"
        APPROVED = "approved"
        REJECTED = "rejected"
        CANCELLED = "cancelled"

    flat = _flat()
    gate = _gate()
    visit = models.ForeignKey(
        "visitors.Visit", on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    plate = models.CharField(max_length=20)
    vehicle_type = models.CharField(max_length=10, choices=Type.choices)
    driver = models.CharField(max_length=150, blank=True, default="")
    photo = models.FileField(upload_to=vehicle_path, max_length=200, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    decided_by = _user(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    resident_vehicle = models.ForeignKey(
        ResidentVehicle, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    checked_in_at = models.DateTimeField(null=True, blank=True)
    checked_out_at = models.DateTimeField(null=True, blank=True)
    registered_by = _user()
    idempotency_key = models.CharField(max_length=80, blank=True, default="")
    request_hash = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        db_table = "vehicle_entries"
        constraints = [
            models.UniqueConstraint(
                fields=["society", "plate"],
                condition=Q(checked_in_at__isnull=False, checked_out_at__isnull=True),
                name="vehicles_one_inside_per_plate",
            ),
            models.UniqueConstraint(
                fields=["society", "registered_by", "idempotency_key"], condition=~Q(idempotency_key=""),
                name="vehicles_key_unique",
            ),
        ]
        indexes = [models.Index(fields=["flat", "created_at"], name="vehicles_flat_created")]


class MaterialMovement(SocietyScopedModel):
    class Direction(models.TextChoices):
        IN = "in"
        OUT = "out"

    class Status(models.TextChoices):
        PENDING = "pending"
        APPROVED = "approved"
        REJECTED = "rejected"
        CANCELLED = "cancelled"

    flat = _flat()
    direction = models.CharField(max_length=3, choices=Direction.choices)
    items = models.CharField(max_length=500)
    carrier = models.CharField(max_length=150, blank=True, default="")
    plate = models.CharField(max_length=20, blank=True, default="")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    registered_by = _user()
    decided_by = _user(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)
    moved_at = models.DateTimeField(null=True, blank=True)
    moved_by = _user(null=True, blank=True)
    idempotency_key = models.CharField(max_length=80, blank=True, default="")
    request_hash = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        db_table = "material_movements"
        constraints = [
            models.UniqueConstraint(
                fields=["society", "registered_by", "idempotency_key"], condition=~Q(idempotency_key=""),
                name="movements_key_unique",
            )
        ]
