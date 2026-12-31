"""Mail through a society's or RWP's own SMTP account."""
import ipaddress
import smtplib
import socket

from django.conf import settings
from django.core.mail import EmailMessage, get_connection
from django.core.mail.backends.smtp import EmailBackend

from smly_apps.notifications.models import ChannelAccount
from smly_apps.payments.crypto import decrypt

PORTS = (25, 465, 587, 2525)
SMTP = "django.core.mail.backends.smtp.EmailBackend"


class MailServerNotFoundOrPrivate(ValueError):
    """The name of this is what an admin sees after a test send."""


def addresses(host: str, port: int) -> list:
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return []
    return [entry[4][0] for entry in found]


def public(found: list) -> bool:
    return bool(found) and all(ipaddress.ip_address(address).is_global for address in found)


def public_host(host: str, port: int) -> list:
    """The host's addresses, or none if any leads into our own network: a society admin types it."""
    found = addresses(host, port)
    return found if public(found) else []


def _pinned(base: type, checked: list) -> type:
    """Connects only to the addresses that were checked; TLS still verifies the host's name."""

    class Pinned(base):
        def _get_socket(self, host, port, timeout):
            last: OSError | None = None
            for address in checked:
                try:
                    return super()._get_socket(address, port, timeout)
                except OSError as error:
                    last = error
            raise last

    return Pinned


class PinnedBackend(EmailBackend):
    def __init__(self, *args, checked: list, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.checked = checked

    @property
    def connection_class(self):
        return _pinned(smtplib.SMTP_SSL if self.use_ssl else smtplib.SMTP, self.checked)


def send_mail(account: ChannelAccount, to: str, subject: str, body: str) -> None:
    checked = public_host(account.host, account.port)
    if not checked:
        raise MailServerNotFoundOrPrivate("The mail server address is not a public one")
    options = {}
    if settings.EMAIL_BACKEND == SMTP:
        options = {"backend": f"{__name__}.PinnedBackend", "checked": checked}
    connection = get_connection(
        host=account.host, port=account.port, username=account.username,
        password=decrypt(account.secret), use_ssl=account.port == 465,
        use_tls=account.port != 465, timeout=10, **options,
    )
    EmailMessage(subject, body, account.sender, [to], connection=connection).send()
