"""SMS and WhatsApp providers plug in here. None is chosen yet.

A sender class has `send(account, to, text, template_id)` and raises when the provider refuses.
It is named by `SMS_SENDER` or `WHATSAPP_SENDER`; `account.secret` is encrypted.
"""
from django.conf import settings
from django.utils.module_loading import import_string


def provider(channel: str):
    path = {"sms": settings.SMS_SENDER, "whatsapp": settings.WHATSAPP_SENDER}[channel]
    return import_string(path)() if path else None
