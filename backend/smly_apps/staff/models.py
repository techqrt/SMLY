from django.conf import settings
from django.db import models
from django.db.models import Q

from smly_apps.common.tenancy import SocietyScopedModel


class Staff(SocietyScopedModel):
    """A person the society employs. No `left_on` means still employed. Only guards sign in."""

    class Type(models.TextChoices):
        GUARD = "guard"
        HOUSEKEEPING = "housekeeping"
        MAINTENANCE = "maintenance"
        OTHER = "other"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, blank=True, default="")
    staff_type = models.CharField(max_length=20, choices=Type.choices)
    joined_on = models.DateField()
    left_on = models.DateField(null=True, blank=True)

    class Meta:
        db_table = "staff"
        constraints = [
            models.UniqueConstraint(
                fields=["society", "phone"],
                condition=Q(left_on__isnull=True) & ~Q(phone=""),
                name="staff_one_current_per_phone",
            ),
            models.UniqueConstraint(
                fields=["society", "user"],
                condition=Q(left_on__isnull=True, user__isnull=False),
                name="staff_one_current_per_user",
            ),
        ]
