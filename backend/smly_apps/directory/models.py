from django.db import models

from smly_apps.common.tenancy import SocietyScopedModel


class EmergencyContact(SocietyScopedModel):
    """A number to call. Text, not a phone field: short codes such as 100 and 108 are numbers too."""

    class Kind(models.TextChoices):
        AMBULANCE = "ambulance"
        POLICE = "police"
        FIRE = "fire"
        HOSPITAL = "hospital"
        ELECTRICIAN = "electrician"
        PLUMBER = "plumber"
        LIFT = "lift"
        OTHER = "other"

    name = models.CharField(max_length=150)
    kind = models.CharField(max_length=20, choices=Kind.choices)
    phone = models.CharField(max_length=20)
    notes = models.CharField(max_length=300, blank=True, default="")
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "emergency_contacts"
