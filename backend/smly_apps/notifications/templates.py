"""Filling a template. Only the named placeholders; never `str.format`."""
import re

PLACEHOLDERS = ("title", "message", "society", "name", "number", "flat", "amount", "due")
ALWAYS = ("title", "message", "society", "name")
_FIELD = re.compile(r"\{([^{}]*)\}")

_FAMILIES = {
    "visit": "registered updated cancelled approved rejected checked_in checked_out",
    "delivery": "registered approved rejected cancelled checked_in checked_out left_at_gate received",
    "vehicle": "registered approved rejected cancelled checked_in checked_out registration_removed",
    "movement": "registered approved rejected cancelled moved",
    "worker": "entered",
    "bill": "issued skipped reminder_before reminder_due reminder_overdue",
    "payment": "received reversed unapplied refund_failed refunded refund_outside",
    "complaint": "raised changed cancelled unassigned assigned started completed in_review sent_back "
                 "reopened rejected review_due",
    "work": "released",
    "work_order": "complaint_closed on_hold changed cancelled approved increase_rejected rejected "
                  "unassigned assigned in_review sent_back needs_approval overdue",
    "booking": "requested accepted declined completed cancelled",
    "booking_amenity": "requested changed approved rejected cancelled refund",
    "broadcast": "message withdrawn",
    "emergency": "alert withdrawn sos",
    "announcement": "published cancelled updated",
    "notice": "published cancelled updated",
    "event": "published cancelled updated",
    "poll": "published closed withdrawn",
    "document": "published updated",
    "meeting": "reminder invited changed cancelled minutes removed",
    "chat": "reported",
    "asset": "maintenance_due maintenance_done stock_low",
    "backup": "failed",
    "sender": "failed",
}
EVENTS = frozenset(f"{family}_{what}" for family, words in _FAMILIES.items() for what in words.split())


def placeholders_of(event: str) -> tuple:
    """Only the money messages carry a number, flat, amount and date."""
    money = event.startswith(("bill_", "payment_")) and event != "bill_skipped"
    return PLACEHOLDERS if money else ALWAYS


def unknown(text: str) -> list:
    return sorted(set(_FIELD.findall(text)) - set(PLACEHOLDERS))


def unclosed(text: str) -> bool:
    rest = _FIELD.sub("", text)
    return "{" in rest or "}" in rest


def missing_for(event: str, text: str) -> list:
    return sorted(set(_FIELD.findall(text)) - set(placeholders_of(event)))


def fill(text: str, notification) -> str:
    """Raises KeyError when the message has nothing for a placeholder."""
    values = {
        "title": notification.title, "message": notification.body,
        "society": notification.society.name, "name": notification.user.name,
        **{key: str(value) for key, value in notification.data.items() if key in PLACEHOLDERS},
    }
    return _FIELD.sub(lambda found: values[found.group(1)], text)
