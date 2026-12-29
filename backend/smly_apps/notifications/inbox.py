"""Writes the inbox entry and what has to be sent for it, inside the caller's transaction."""
from smly_apps.accounts.models import User
from smly_apps.notifications.models import Category, Channel, Notification, NotificationDelivery
from smly_apps.notifications.preferences import chosen
from smly_apps.organizations.models import Society

CATEGORIES = {
    "visit": Category.GATE,
    "delivery": Category.GATE,
    "movement": Category.GATE,
    "vehicle": Category.GATE,
    "bill": Category.BILLING,
    "payment": Category.BILLING,
    "complaint": Category.WORK,
    "work": Category.WORK,
    "booking": Category.BOOKINGS,
}


def store(
    event: str, data: dict, users: list, title: str, body: str, required: bool = False, dedupe: str | None = None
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
            body=body[:300], data=data, dedupe_key=dedupe,
        )
        told.append(user_id)
        wanted = chosen(user_id)
        for channel in Channel.values:
            if wanted[(category, channel)] or (required and channel == Channel.PUSH):
                deliveries.append(NotificationDelivery.objects.create(notification=row, channel=channel).pk)
    return deliveries, told
