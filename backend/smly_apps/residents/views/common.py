from django.db.models import QuerySet

from smly_apps.common.mapper import map_rows

OCCUPANCY_COLUMNS = {
    "id": "occupancyId",
    "resident_id": "residentId",
    "resident__user__name": "name",
    "resident__user__phone": "phone",
    "resident__user__email": "email",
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
# A resident's view of their own family: what was typed, not what the account holds.
FAMILY_COLUMNS = {
    **{key: value for key, value in OCCUPANCY_COLUMNS.items() if not key.startswith("resident__user__")},
    "entered_name": "name",
    "entered_contact": "contact",
}


def occupancy_rows(queryset: QuerySet, columns: dict = OCCUPANCY_COLUMNS) -> list:
    return map_rows(list(queryset.values(*columns)), columns)


def family_rows(queryset: QuerySet, full: bool) -> list:
    """`full` is for staff with `resident.view`; otherwise only the typed name and contact."""
    if full:
        return occupancy_rows(queryset)
    rows = occupancy_rows(queryset, FAMILY_COLUMNS)
    for row in rows:
        contact = row.pop("contact")
        row["phone"], row["email"] = (None, contact) if "@" in contact else (contact, None)
    return rows
