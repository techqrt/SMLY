from django.apps import AppConfig
from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


class AccountsConfig(AppConfig):
    name = "smly_apps.accounts"

    def ready(self) -> None:
        from smly_apps.accounts import authentication  # noqa: F401  registers the schema extension

        if not settings.DEBUG and settings.OTP_SENDER.endswith(".ConsoleOtpSender"):
            raise ImproperlyConfigured("OTP_SENDER prints codes to the console; set a real sender")
