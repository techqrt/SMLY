import sys

from django.conf import settings
from django.utils.module_loading import import_string


class ConsoleOtpSender:
    """Development only: prints the message. Refused at startup when DEBUG is off."""

    def send(self, identifier: str, message: str) -> None:
        print(f"[OTP to {identifier}] {message}", file=sys.stderr)


def get_sender():
    return import_string(settings.OTP_SENDER)()
