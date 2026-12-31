"""Writes the inbox entry and what has to be sent for it, inside the caller's transaction."""
from smly_apps.accounts.models import User
from smly_apps.notifications.models import Category, Channel, Notification, NotificationDelivery
from smly_apps.notifications.preferences import chosen
from smly_apps.organizations.models import Society

CATEGORIES = {
    "visit": Category.GATE,
    "delivery": Category.GATE,
    "movement": Category.GATE,
    "worker": Category.GATE,
    "vehicle": Category.GATE,
    "bill": Category.BILLING,
    "payment": Category.BILLING,
    "complaint": Category.WORK,
    "work": Category.WORK,
    "booking": Category.BOOKINGS,
    "broadcast": Category.SOCIETY,
    "emergency": Category.EMERGENCY,
    "announcement": Category.SOCIETY,
    "notice": Category.SOCIETY,
    "event": Category.SOCIETY,
    "poll": Category.SOCIETY,
    "document": Category.SOCIETY,
    "meeting": Category.SOCIETY,
    "chat": Category.SOCIETY,
    "asset": Category.WORK,
    "backup": Category.SOCIETY,
    "sender": Category.SOCIETY,
}


def _channels(user_id: int, category: str, required: bool) -> list:
    wanted = chosen(user_id)
    if category == Category.EMERGENCY:
        # Every channel; WhatsApp only for those who have opted in to it anywhere.
        opted = any(on for (_, channel), on in wanted.items() if channel == Channel.WHATSAPP)
        return [c for c in Channel.values if c != Channel.WHATSAPP or opted]
    return [c for c in Channel.values if wanted[(category, c)] or (required and c == Channel.PUSH)]


def store(
    event: str, data: dict, users: list, title: str, body: str, required: bool = False,
    dedupe: str | None = None, broadcast=None,
) -> tuple:
    """Returns (delivery ids, users who got a new entry). `required` pushes whatever was chosen."""
    society = Society.objects.get(pk=data["societyId"])
    category = CATEGORIES.get(event.split("_")[0], Category.SOCIETY)
    deliveries, told = [], []
    for user_id in User.objects.filter(pk__in=users, is_active=True).values_list("pk", flat=True):
        if dedupe and Notification.objects.filter(user_id=user_id, dedupe_key=dedupe).exists():
            continue
        row = Notification.objects.create(
            society=society, user_id=user_id, category=category, event=event, title=title,
            body=body[:300], data=data, dedupe_key=dedupe, broadcast=broadcast,
        )
        told.append(user_id)
        for channel in _channels(user_id, category, required):
            deliveries.append(NotificationDelivery.objects.create(notification=row, channel=channel).pk)
    return deliveries, told
