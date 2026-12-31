"""A person as one society knows them: what it typed itself, never another society's (ADR 035)."""
from smly_apps.access.models import Membership
from smly_apps.accounts.models import User
from smly_apps.residents.models import Occupancy
from smly_apps.service_providers.models import ServiceProvider
from smly_apps.staff.models import Staff

UNNAMED = "Society admin"


def known_as(society_id: int, user_ids) -> dict:
    """{user id: (name, phone or None)}.

    The account's own name and phone are used only when no other society has anything to do with it.
    """
    ids = {pk for pk in user_ids if pk}
    typed: dict = {}
    sources = (
        Occupancy.objects.filter(resident__user_id__in=ids, society_id=society_id).exclude(entered_name="")
        .order_by("-pk").values_list("resident__user_id", "entered_name", "entered_contact"),
        Staff.objects.filter(user_id__in=ids, society_id=society_id).order_by("-pk")
        .values_list("user_id", "name", "phone"),
        ServiceProvider.objects.filter(user_id__in=ids, society_id=society_id).order_by("-pk")
        .values_list("user_id", "contact_person", "phone"),
        Membership.objects.filter(user_id__in=ids, society_id=society_id).exclude(entered_name="")
        .order_by("-pk").values_list("user_id", "entered_name", "entered_name"),
    )
    for number, rows in enumerate(sources):
        for user_id, name, contact in rows:
            # A membership holds a name only; no contact was typed with it.
            typed.setdefault(user_id, (name, None if number == 3 else contact))
    elsewhere = set(
        Membership.objects.filter(user_id__in=ids, society_id__isnull=False)
        .exclude(society_id=society_id).values_list("user_id", flat=True)
    )
    result = {}
    for user_id, name, phone in User.objects.filter(pk__in=ids).values_list("pk", "name", "phone"):
        own = None if user_id in elsewhere else phone
        if user_id in typed:
            entered, contact = typed[user_id]
            contact = own if not contact else None if "@" in contact else contact
            result[user_id] = (entered, contact)
        else:
            result[user_id] = (UNNAMED if user_id in elsewhere else name, own)
    return result


def shown_names(rows: list, fields: tuple) -> None:
    """Replaces each row's `<field>__name` with what its society typed. Rows need `<field>_id` too."""
    by_society: dict = {}
    for row in rows:
        by_society.setdefault(row["society_id"], []).append(row)
    for society_id, found in by_society.items():
        people = known_as(society_id, [row[f"{field}_id"] for row in found for field in fields])
        for row in found:
            for field in fields:
                pk = row[f"{field}_id"]
                row[f"{field}__name"] = people[pk][0] if pk in people else None
