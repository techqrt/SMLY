from django.conf import settings
from django.db import models
from django.db.models import F, Q
from django.db.models.functions import Lower

from smly_apps.common.tenancy import SocietyScopedModel
from smly_apps.finance.models import money


class Amenity(SocietyScopedModel):
    name = models.CharField(max_length=100)
    description = models.CharField(max_length=500, blank=True, default="")
    opens_at = models.TimeField()
    closes_at = models.TimeField()
    capacity = models.PositiveSmallIntegerField(default=1)
    """How many bookings may overlap."""
    max_minutes = models.PositiveSmallIntegerField()
    days_ahead = models.PositiveSmallIntegerField(default=30)
    per_flat_limit = models.PositiveSmallIntegerField(default=2)
    """Upcoming bookings one flat may hold; a manager booking for a flat is not held to it."""
    needs_approval = models.BooleanField(default=True)
    fee = money(default=0)
    """Per booking; nothing is billed when it is zero."""
    fund = models.ForeignKey("finance.Fund", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    category = models.ForeignKey(
        "maintenance.ChargeCategory", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "amenities"
        constraints = [
            models.UniqueConstraint("society", Lower("name"), name="amenities_name"),
            models.CheckConstraint(condition=Q(closes_at__gt=F("opens_at")), name="amenities_hours"),
        ]


class AmenityBooking(SocietyScopedModel):
    class Status(models.TextChoices):
        PENDING = "pending"
        APPROVED = "approved"
        REJECTED = "rejected"
        CANCELLED = "cancelled"

    amenity = models.ForeignKey(Amenity, on_delete=models.PROTECT, related_name="+")
    flat = models.ForeignKey("units.Flat", on_delete=models.PROTECT, related_name="+")
    booked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    status = models.CharField(max_length=10, choices=Status.choices)
    decided_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    reason = models.CharField(max_length=300, blank=True, default="")
    """Why it was rejected or cancelled."""
    fee = money(default=0)
    """Copied when booked, so a later price change does not reach it."""
    fund = models.ForeignKey("finance.Fund", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    category = models.ForeignKey(
        "maintenance.ChargeCategory", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    """Copied with the fee, so a later change to the amenity does not leave it unbillable."""
    bill = models.ForeignKey("maintenance.Bill", on_delete=models.PROTECT, null=True, blank=True, related_name="+")

    class Meta:
        db_table = "amenity_bookings"
        constraints = [models.CheckConstraint(condition=Q(ends_at__gt=F("starts_at")), name="bookings_times")]
        indexes = [models.Index(fields=["amenity", "starts_at"], name="amenity_bookings_time")]


HELD = (AmenityBooking.Status.PENDING, AmenityBooking.Status.APPROVED)
"""The states that take up a place."""
