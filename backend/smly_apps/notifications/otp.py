"""Sign-in codes through RWP's account only. Never stored or logged.

A society's mail server is its admin's to run, so a code sent through it could be read there.
Selected with `OTP_SENDER=smly_apps.notifications.otp.AccountOtpSender`.
"""
import logging

from smly_apps.notifications.email import send_mail
from smly_apps.notifications.models import ChannelAccount
from smly_apps.notifications.providers import provider

logger = logging.getLogger(__name__)


class AccountOtpSender:
    def send(self, identifier: str, message: str) -> None:
        # A failure is not reported to the caller: only real accounts are sent to, so an
        # error would tell which identifiers exist.
        try:
            self._send(identifier, message)
        except Exception as error:
            logger.error("A sign-in code could not be sent: %s", type(error).__name__)

    def _send(self, identifier: str, message: str) -> None:
        channel = "email" if "@" in identifier else "sms"
        account = ChannelAccount.objects.filter(channel=channel, society__isnull=True, is_active=True).first()
        if account is None:
            logger.error("No %s account can send sign-in codes", channel)
        elif channel == "email":
            subject = "Your SMLY sign-in code" if message.startswith("Your SMLY code") else "A message from SMLY"
            send_mail(account, identifier, subject, message)
        elif (sender := provider("sms")) is None:
            logger.error("No SMS provider is connected")
        else:
            sender.send(account, identifier, message, account.otp_template_id)
