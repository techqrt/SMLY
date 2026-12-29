"""Gateway secrets are stored encrypted. The key comes from the environment, never the database."""
from cryptography.fernet import Fernet, InvalidToken, MultiFernet
from django.conf import settings

from smly_apps.payments.errors import NotConfigured


def _fernet() -> MultiFernet:
    # Several keys, newest first, allow the key to be replaced without losing old secrets.
    try:
        return MultiFernet([Fernet(key) for key in settings.PAYMENT_ENCRYPTION_KEYS])
    except ValueError as error:
        raise NotConfigured from error


def encrypt(value: str) -> str:
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str) -> str:
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken as error:
        raise NotConfigured from error
