"""Who wants what where. The inbox is always on."""
from smly_apps.notifications.models import Category, Channel, NotificationPreference

# Push is on unless turned off; email only for money, SMS and WhatsApp only if turned on.
# Emergencies are not a choice.
ON_BY_DEFAULT = {(category, Channel.PUSH) for category in Category.values} | {(Category.BILLING, Channel.EMAIL)}


def chosen(user_id: int) -> dict:
    """Every (category, channel) with whether it is on."""
    found = {
        (category, channel): (category, channel) in ON_BY_DEFAULT
        for category in Category.values
        if category != Category.EMERGENCY
        for channel in Channel.values
    }
    for row in NotificationPreference.objects.filter(user_id=user_id):
        found[(row.category, row.channel)] = row.enabled
    return found
