"""A society's own list of outside providers and what they offer."""
from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from smly_apps.common.tenancy import SocietyScopedModel


class ServiceCategory(SocietyScopedModel):
    name = models.CharField(max_length=100)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "service_categories"
        constraints = [models.UniqueConstraint("society", Lower("name"), name="service_categories_name_unique")]


class ServiceProvider(SocietyScopedModel):
    """The phone is the provider's sign-in, so it never changes."""

    business_name = models.CharField(max_length=150)
    contact_person = models.CharField(max_length=150)
    phone = models.CharField(max_length=20)
    email = models.EmailField(blank=True, default="")
    address = models.CharField(max_length=300, blank=True, default="")
    service_area = models.CharField(max_length=200, blank=True, default="")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "service_providers"
        constraints = [
            models.UniqueConstraint(
                fields=["society", "user"], condition=Q(is_active=True), name="service_providers_once"
            )
        ]


class ProviderService(SocietyScopedModel):
    class PriceUnit(models.TextChoices):
        VISIT = "visit"
        HOUR = "hour"
        JOB = "job"
        MONTH = "month"

    provider = models.ForeignKey(ServiceProvider, on_delete=models.PROTECT, related_name="services")
    category = models.ForeignKey(ServiceCategory, on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=150)
    description = models.CharField(max_length=500, blank=True, default="")
    price = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    price_unit = models.CharField(max_length=10, choices=PriceUnit.choices, default=PriceUnit.VISIT)
    is_active = models.BooleanField(default=True)

    class Meta:
        db_table = "provider_services"
        constraints = [
            models.CheckConstraint(condition=Q(price__isnull=True) | Q(price__gt=0), name="provider_services_price")
        ]
