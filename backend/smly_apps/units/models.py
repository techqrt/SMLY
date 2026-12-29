"""A society's structure. A building has either wings or floors directly.

A record never moves to another parent, so the building and wing copied onto a flat stay true.
"""
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from smly_apps.common.tenancy import SocietyScopedModel


class UnitModel(SocietyScopedModel):
    is_active = models.BooleanField(default=True)

    class Meta:
        abstract = True


class Building(UnitModel):
    name = models.CharField(max_length=100)

    class Meta:
        db_table = "buildings"
        constraints = [models.UniqueConstraint("society", Lower("name"), name="buildings_name_unique")]


class Wing(UnitModel):
    building = models.ForeignKey(Building, on_delete=models.PROTECT, related_name="wings")
    name = models.CharField(max_length=100)

    class Meta:
        db_table = "wings"
        constraints = [models.UniqueConstraint("building", Lower("name"), name="wings_name_unique")]


class Floor(UnitModel):
    building = models.ForeignKey(Building, on_delete=models.PROTECT, related_name="floors")
    wing = models.ForeignKey(Wing, on_delete=models.PROTECT, null=True, blank=True, related_name="floors")
    number = models.SmallIntegerField()
    name = models.CharField(max_length=100, blank=True, default="")

    class Meta:
        db_table = "floors"
        constraints = [
            models.UniqueConstraint(
                fields=["wing", "number"], condition=Q(wing__isnull=False), name="floors_number_unique_in_wing"
            ),
            models.UniqueConstraint(
                fields=["building", "number"],
                condition=Q(wing__isnull=True),
                name="floors_number_unique_in_building",
            ),
        ]


class Flat(UnitModel):
    building = models.ForeignKey(Building, on_delete=models.PROTECT, related_name="flats")
    wing = models.ForeignKey(Wing, on_delete=models.PROTECT, null=True, blank=True, related_name="flats")
    floor = models.ForeignKey(Floor, on_delete=models.PROTECT, related_name="flats")
    number = models.CharField(max_length=20)
    flat_type = models.CharField(max_length=50, blank=True, default="")
    area_sqft = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    class Meta:
        db_table = "flats"
        constraints = [
            models.UniqueConstraint(
                "wing", Lower("number"), condition=Q(wing__isnull=False), name="flats_number_unique_in_wing"
            ),
            models.UniqueConstraint(
                "building", Lower("number"), condition=Q(wing__isnull=True), name="flats_number_unique_in_building"
            ),
        ]
