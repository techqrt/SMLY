import logging
import sys
from concurrent.futures import ThreadPoolExecutor

from django.conf import settings
from django.db import connections
from django.utils.module_loading import import_string


class ConsoleOtpSender:
    """Development only: prints the message. Refused at startup when DEBUG is off."""

    def send(self, identifier: str, message: str) -> None:
        print(f"[OTP to {identifier}] {message}", file=sys.stderr)


def get_sender():
    return import_string(settings.OTP_SENDER)()


logger = logging.getLogger(__name__)
_senders = ThreadPoolExecutor(max_workers=8, thread_name_prefix="sender")


def deliver(identifier: str, message: str) -> None:
    """Sends after the reply, so its time tells nothing and a slow provider holds up nobody."""
    if settings.OTP_SEND_IN_BACKGROUND:
        _senders.submit(_deliver_in_background, identifier, message)
    else:
        get_sender().send(identifier, message)


def _deliver_in_background(identifier: str, message: str) -> None:
    try:
        get_sender().send(identifier, message)
    except Exception as error:
        # The type only: a provider's error text can hold the number or the code.
        logger.error("A message could not be sent: %s", type(error).__name__)
    finally:
        connections.close_all()
