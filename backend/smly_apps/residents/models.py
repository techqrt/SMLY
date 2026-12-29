from django.conf import settings
from django.db import models
from django.db.models import Q

from smly_apps.common.tenancy import SocietyScopedModel


class Resident(SocietyScopedModel):
    """One person in one society. The name and phone live on the account."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    emergency_contact_name = models.CharField(max_length=150, blank=True, default="")
    emergency_contact_phone = models.CharField(max_length=20, blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "residents"
        constraints = [models.UniqueConstraint(fields=["user", "society"], name="residents_one_per_society")]


class Occupancy(SocietyScopedModel):
    """A resident's link to a flat. No end date means current; ended rows are the history."""

    class Relation(models.TextChoices):
        OWNER = "owner"
        TENANT = "tenant"
        FAMILY = "family"

    resident = models.ForeignKey(Resident, on_delete=models.PROTECT, related_name="occupancies")
    flat = models.ForeignKey("units.Flat", on_delete=models.PROTECT, related_name="occupancies")
    relation = models.CharField(max_length=10, choices=Relation.choices)
    lives_here = models.BooleanField(default=True)
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)
    sponsor = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="family")
    can_approve_visitors = models.BooleanField(default=False)
    can_pay_bills = models.BooleanField(default=False)
    # What was typed when the person was added. Residents see these, never the account's own
    # name or contacts, so adding a number cannot reveal who holds it.
    entered_name = models.CharField(max_length=150)
    entered_contact = models.CharField(max_length=254)

    class Meta:
        db_table = "occupancies"
        constraints = [
            models.UniqueConstraint(
                fields=["resident", "flat"], condition=Q(end_date__isnull=True), name="occupancies_one_current"
            ),
            models.CheckConstraint(
                condition=Q(relation="family", sponsor__isnull=False)
                | (~Q(relation="family") & Q(sponsor__isnull=True)),
                name="occupancies_family_has_sponsor",
            ),
            models.CheckConstraint(
                condition=Q(end_date__isnull=True) | Q(end_date__gte=models.F("start_date")),
                name="occupancies_end_after_start",
            ),
        ]


class Invitation(SocietyScopedModel):
    """An offer to join. It gives nothing until the holder of the phone or email accepts it."""

    class Kind(models.TextChoices):
        RESIDENT = "resident"
        FAMILY = "family"
        STAFF = "staff"

    class Status(models.TextChoices):
        PENDING = "pending"
        ACCEPTED = "accepted"
        REVOKED = "revoked"
        EXPIRED = "expired"

    identifier = models.CharField(max_length=254)
    name = models.CharField(max_length=150)
    kind = models.CharField(max_length=10, choices=Kind.choices)
    flat = models.ForeignKey("units.Flat", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    relation = models.CharField(max_length=10, blank=True, default="")
    lives_here = models.BooleanField(default=True)
    sponsor = models.ForeignKey(
        "residents.Occupancy", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    can_approve_visitors = models.BooleanField(default=False)
    can_pay_bills = models.BooleanField(default=False)
    staff_type = models.CharField(max_length=20, blank=True, default="")
    invited_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    expires_at = models.DateTimeField()
    sent_at = models.DateTimeField()
    send_count = models.PositiveSmallIntegerField(default=1)

    class Meta:
        db_table = "invitations"
        constraints = [
            models.UniqueConstraint(
                fields=["society", "identifier", "flat"],
                condition=Q(status="pending", flat__isnull=False),
                name="invitations_one_pending_per_flat",
            ),
            models.UniqueConstraint(
                fields=["society", "identifier"],
                condition=Q(status="pending", flat__isnull=True),
                name="invitations_one_pending_staff",
            ),
        ]
