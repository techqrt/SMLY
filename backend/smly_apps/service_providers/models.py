"""A society's own list of outside providers and what they offer."""
from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

from smly_apps.common.tenancy import SocietyScopedModel
from smly_apps.finance.models import Method


def _user(**kwargs) -> models.ForeignKey:
    return models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", **kwargs)


def _money() -> models.DecimalField:
    return models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)


def invoice_path(row: "ProviderInvoice", filename: str) -> str:
    return f"invoices/{row.society_id}/{filename}"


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


class ServiceBooking(SocietyScopedModel):
    """No flat means the society booked it. Money is paid outside and only recorded here."""

    class Status(models.TextChoices):
        REQUESTED = "requested"
        ACCEPTED = "accepted"
        DECLINED = "declined"
        COMPLETED = "completed"
        CANCELLED = "cancelled"

    provider = models.ForeignKey(ServiceProvider, on_delete=models.PROTECT, related_name="+")
    service = models.ForeignKey(ProviderService, on_delete=models.PROTECT, related_name="+")
    flat = models.ForeignKey("units.Flat", on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    booked_by = _user()
    preferred_at = models.DateTimeField(null=True, blank=True)
    notes = models.CharField(max_length=500, blank=True, default="")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.REQUESTED)
    quoted_price = _money()
    final_amount = _money()
    decline_reason = models.CharField(max_length=300, blank=True, default="")
    answered_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    paid_amount = _money()
    paid_on = models.DateField(null=True, blank=True)
    paid_method = models.CharField(max_length=20, choices=Method.choices, blank=True, default="")
    idempotency_key = models.CharField(max_length=80, blank=True, default="")
    request_hash = models.CharField(max_length=64, blank=True, default="")

    class Meta:
        db_table = "service_bookings"
        constraints = [
            models.UniqueConstraint(
                fields=["society", "booked_by", "idempotency_key"], condition=~Q(idempotency_key=""),
                name="service_bookings_key_unique",
            )
        ]
        indexes = [models.Index(fields=["flat", "created_at"], name="service_bookings_flat")]


class ServiceReview(SocietyScopedModel):
    """A hidden review stays on record and no longer counts towards the rating."""

    booking = models.OneToOneField(ServiceBooking, on_delete=models.PROTECT, related_name="+")
    rating = models.PositiveSmallIntegerField()
    comment = models.CharField(max_length=500, blank=True, default="")
    hidden_at = models.DateTimeField(null=True, blank=True)
    hidden_by = _user(null=True, blank=True)
    hidden_reason = models.CharField(max_length=300, blank=True, default="")

    class Meta:
        db_table = "service_reviews"
        constraints = [
            models.CheckConstraint(condition=Q(rating__gte=1, rating__lte=5), name="service_reviews_rating")
        ]


class ProviderInvoice(SocietyScopedModel):
    """What a provider bills the society. Money moves only through the expense made from it."""

    class Status(models.TextChoices):
        OPEN = "open"
        EXPENSED = "expensed"
        CANCELLED = "cancelled"

    provider = models.ForeignKey(ServiceProvider, on_delete=models.PROTECT, related_name="+")
    booking = models.ForeignKey(
        ServiceBooking, on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    number = models.CharField(max_length=100)
    invoice_date = models.DateField()
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    description = models.CharField(max_length=500)
    file = models.FileField(upload_to=invoice_path, max_length=200, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    expense = models.ForeignKey(
        "finance.Expense", on_delete=models.PROTECT, null=True, blank=True, related_name="+"
    )
    created_by = _user()

    class Meta:
        db_table = "provider_invoices"
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "number"], condition=~Q(status="cancelled"), name="provider_invoices_once"
            ),
            models.CheckConstraint(condition=Q(amount__gt=0), name="provider_invoices_amount"),
        ]
