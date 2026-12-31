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
    follows = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    """The job whose completion or cancellation made this one."""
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


def _stock(**kwargs) -> models.DecimalField:
    """Stock may be counted in litres or metres, so not only whole numbers."""
    return models.DecimalField(max_digits=12, decimal_places=2, **kwargs)


class InventoryItem(SocietyScopedModel):
    name = models.CharField(max_length=150)
    unit = models.CharField(max_length=20)
    quantity = _stock(default=0)
    """Changed only by a stock transaction."""
    minimum_quantity = _stock(null=True, blank=True)
    place = models.CharField(max_length=150, blank=True, default="")
    is_active = models.BooleanField(default=True)
    low_told_at = models.DateTimeField(null=True, blank=True)
    """Set while the admins have been told it is low."""

    class Meta:
        db_table = "inventory_items"
        constraints = [
            models.UniqueConstraint("society", Lower("name"), name="inventory_items_name"),
            models.CheckConstraint(condition=Q(quantity__gte=0), name="inventory_items_not_negative"),
        ]


class InventoryTransaction(SocietyScopedModel):
    """Added to, never changed: a mistake is put right by another one."""

    class Direction(models.TextChoices):
        IN = "in"
        OUT = "out"

    item = models.ForeignKey(InventoryItem, on_delete=models.PROTECT, related_name="+")
    direction = models.CharField(max_length=3, choices=Direction.choices)
    quantity = _stock()
    balance_after = _stock()
    note = models.CharField(max_length=300, blank=True, default="")
    asset = models.ForeignKey(Asset, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    is_adjustment = models.BooleanField(default=False)
    """A correction to a counted quantity, not stock received or used."""
    idempotency_key = models.CharField(max_length=80, blank=True, default="")
    request_hash = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        db_table = "inventory_transactions"
        indexes = [models.Index(fields=["item", "-created_at"], name="inventory_history")]
        constraints = [
            models.UniqueConstraint(
                fields=["society", "idempotency_key"], condition=~Q(idempotency_key=""), name="inventory_key"
            )
        ]
