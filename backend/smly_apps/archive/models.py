from django.db import models


class ArchivedRecord(models.Model):
    """A copy that stands alone: it is in another database, so names are written out."""

    class Kind(models.TextChoices):
        VISIT = "visit"
        DELIVERY = "delivery"
        VEHICLE = "vehicle"

    kind = models.CharField(max_length=10, choices=Kind.choices)
    source_id = models.BigIntegerField()
    organization_id = models.BigIntegerField()
    society_id = models.BigIntegerField()
    flat_number = models.CharField(max_length=20)
    building_name = models.CharField(max_length=100)
    name = models.CharField(max_length=150, blank=True, default="")
    phone = models.CharField(max_length=20, blank=True, default="")
    plate = models.CharField(max_length=20, blank=True, default="")
    occurred_at = models.DateTimeField()
    details = models.JSONField(default=dict)
    files = models.JSONField(default=list)
    """Where each photo or document is in private storage. The files do not move."""
    archived_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "archived_records"
        constraints = [models.UniqueConstraint(fields=["kind", "source_id"], name="archived_once")]
        indexes = [models.Index(fields=["society_id", "occurred_at"], name="archived_society_time")]
