from django.db.models import Case, CharField, F, OuterRef, QuerySet, Subquery, Value, When

from smly_apps.common.mapper import map_rows
from smly_apps.residents.models import Occupancy

# Name and contact are what was typed when the person was added, never the account's own, so
# adding a number cannot reveal who holds it.
OCCUPANCY_COLUMNS = {
    "id": "occupancyId",
    "resident_id": "residentId",
    "entered_name": "name",
    "shown_phone": "phone",
    "shown_email": "email",
    "flat_id": "flatId",
    "flat__number": "flatNumber",
    "flat__building__name": "buildingName",
    "flat__wing__name": "wingName",
    "relation": "relation",
    "lives_here": "livesHere",
    "start_date": "startDate",
    "end_date": "endDate",
    "sponsor_id": "sponsorId",
    "can_approve_visitors": "canApproveVisitors",
    "can_pay_bills": "canPayBills",
}
# Residents see who else is in their flat, without contact details.
BASIC_COLUMNS = {"entered_name": "name", "relation": "relation", "lives_here": "livesHere"}


def phone_and_email(field: str) -> dict:
    """Splits a typed contact into the two public columns."""
    nothing = Value(None, output_field=CharField())
    return {
        "shown_phone": Case(When(**{f"{field}__contains": "@"}, then=nothing), default=F(field)),
        "shown_email": Case(When(**{f"{field}__contains": "@"}, then=F(field)), default=nothing),
    }


def with_typed(residents: QuerySet) -> QuerySet:
    """Residents with the name and contact of their latest occupancy."""
    latest = Occupancy.objects.filter(resident=OuterRef("pk")).order_by("-pk")
    return residents.annotate(
        shown_name=Subquery(latest.values("entered_name")[:1]),
        shown_contact=Subquery(latest.values("entered_contact")[:1]),
    ).annotate(**phone_and_email("shown_contact"))


def occupancy_rows(queryset: QuerySet, columns: dict = OCCUPANCY_COLUMNS) -> list:
    return map_rows(list(queryset.annotate(**phone_and_email("entered_contact")).values(*columns)), columns)
