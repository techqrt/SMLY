from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from smly_apps.common.tenancy import SocietyScopedModel
from smly_apps.finance.models import money


class AssetCategory(SocietyScopedModel):
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "asset_categories"
        constraints = [models.UniqueConstraint("society", Lower("name"), name="asset_categories_name")]


class Asset(SocietyScopedModel):
    category = models.ForeignKey(AssetCategory, on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=150)
    place = models.CharField(max_length=150, blank=True, default="")
    serial_number = models.CharField(max_length=100, blank=True, default="")
    bought_on = models.DateField(null=True, blank=True)
    cost = money(null=True, blank=True)
    warranty_until = models.DateField(null=True, blank=True)
    notes = models.CharField(max_length=1000, blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "assets"


class AssetMaintenance(SocietyScopedModel):
    """A job that falls due, and once done, the record of it. Costs here move no money."""

    asset = models.ForeignKey(Asset, on_delete=models.PROTECT, related_name="+")
    title = models.CharField(max_length=150)
    due_on = models.DateField()
    every_months = models.PositiveSmallIntegerField(null=True, blank=True)
    done_on = models.DateField(null=True, blank=True)
    done_by = models.CharField(max_length=150, blank=True, default="")
    cost = money(null=True, blank=True)
    note = models.CharField(max_length=600, blank=True, default="")
    work_order = models.ForeignKey(
        "work_orders.WorkOrder", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    marked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)
    reminded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "asset_maintenance"
        indexes = [
            models.Index(
                fields=["due_on"], name="asset_maintenance_due",
                condition=Q(done_on__isnull=True, cancelled_at__isnull=True),
            )
        ]
