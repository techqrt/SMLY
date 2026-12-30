"""Mail through the society's own SMTP account."""
import ipaddress
import socket

from django.core.mail import EmailMessage, get_connection

from smly_apps.notifications.models import ChannelAccount
from smly_apps.payments.crypto import decrypt

PORTS = (25, 465, 587, 2525)


def public_host(host: str, port: int) -> bool:
    """The host is typed by a society admin: it must not lead into our own network."""
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        return False
    return all(ipaddress.ip_address(entry[4][0]).is_global for entry in found)


def send_mail(account: ChannelAccount, to: str, subject: str, body: str) -> None:
    if not public_host(account.host, account.port):
        raise ValueError("The mail server address is not a public one")
    connection = get_connection(
        host=account.host, port=account.port, username=account.username,
        password=decrypt(account.secret), use_ssl=account.port == 465,
        use_tls=account.port != 465, timeout=10,
    )
    EmailMessage(subject, body, account.sender, [to], connection=connection).send()
