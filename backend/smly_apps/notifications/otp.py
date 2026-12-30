"""Sign-in codes through the person's society account, else RWP's. Never stored or logged.

Selected with `OTP_SENDER=smly_apps.notifications.otp.AccountOtpSender`.
"""
import logging

from smly_apps.access.models import Membership
from smly_apps.accounts.models import User
from smly_apps.notifications.email import send_mail
from smly_apps.notifications.models import ChannelAccount
from smly_apps.notifications.providers import provider

logger = logging.getLogger(__name__)


def account_for(user, channel: str) -> ChannelAccount | None:
    """The oldest membership whose society has the channel set up, else the platform's."""
    accounts = ChannelAccount.objects.filter(channel=channel, is_active=True)
    if user is not None:
        memberships = Membership.objects.filter(user=user, is_active=True, society__is_active=True)
        for society_id in memberships.order_by("created_at", "pk").values_list("society_id", flat=True):
            account = accounts.filter(society_id=society_id).first()
            if account:
                return account
    return accounts.filter(society__isnull=True).first()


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
        account = account_for(User.get_by_identifier(identifier), channel)
        if account is None:
            logger.error("No %s account can send sign-in codes", channel)
        elif channel == "email":
            subject = "Your SMLY sign-in code" if message.startswith("Your SMLY code") else "A message from SMLY"
            send_mail(account, identifier, subject, message)
        elif (sender := provider("sms")) is None:
            logger.error("No SMS provider is connected")
        else:
            sender.send(account, identifier, message, account.otp_template_id)
