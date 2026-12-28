from django.db import models
from django.db.models.functions import Lower

from smly_apps.common.models import ActiveModel


class Organization(ActiveModel):
    name = models.CharField(max_length=150)
    address = models.CharField(max_length=300, blank=True, default="")
    contact_phone = models.CharField(max_length=20, blank=True, default="")
    contact_email = models.EmailField(blank=True, default="")
    settings = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "organizations"
        constraints = [models.UniqueConstraint(Lower("name"), name="organizations_name_unique")]

    def __str__(self) -> str:
        return self.name


class Society(ActiveModel):
    organization = models.ForeignKey(Organization, on_delete=models.PROTECT, related_name="societies")
    name = models.CharField(max_length=150)
    code = models.CharField(max_length=30)
    address = models.CharField(max_length=300, blank=True, default="")
    city = models.CharField(max_length=100, blank=True, default="")
    state = models.CharField(max_length=100, blank=True, default="")
    pincode = models.CharField(max_length=12, blank=True, default="")
    contact_phone = models.CharField(max_length=20, blank=True, default="")
    contact_email = models.EmailField(blank=True, default="")
    settings = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "societies"
        constraints = [
            models.UniqueConstraint("organization", Lower("code"), name="societies_code_unique_per_organization")
        ]

    def __str__(self) -> str:
        return f"{self.name} ({self.code})"
