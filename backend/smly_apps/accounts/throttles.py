import hashlib
from collections.abc import Mapping

from django.core.exceptions import ValidationError
from rest_framework.throttling import SimpleRateThrottle

from smly_apps.accounts.identifiers import normalize_email, normalize_phone


class IpThrottle(SimpleRateThrottle):
    scope = "auth_ip"

    def get_cache_key(self, request, view) -> str:
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


class IdentifierThrottle(SimpleRateThrottle):
    """Limits attempts against one account, whatever address they come from."""

    scope = "auth_identifier"

    def get_cache_key(self, request, view) -> str | None:
        identifier = self._identifier(request.data if isinstance(request.data, Mapping) else {})
        if not identifier:
            return None
        digest = hashlib.sha256(identifier.encode()).hexdigest()
        return self.cache_format % {"scope": self.scope, "ident": digest}

    @staticmethod
    def _identifier(data: Mapping) -> str | None:
        try:
            return normalize_phone(str(data.get("phone") or "")) or normalize_email(str(data.get("email") or ""))
        except ValidationError:
            return None


class LoginTotalThrottle(IdentifierThrottle):
    """Password attempts against one account from every address together."""

    scope = "auth_login_total"


class LoginThrottle(IdentifierThrottle):
    """Password attempts against one account from one address, so a stranger's wrong
    passwords do not block the owner. Codes and resets are counted elsewhere."""

    scope = "auth_login"
    total = None

    def get_cache_key(self, request, view) -> str | None:
        key = super().get_cache_key(request, view)
        return f"{key}_{self.get_ident(request)}" if key else None

    def allow_request(self, request, view) -> bool:
        if not super().allow_request(request, view):
            return False
        # Only an attempt allowed here counts towards the total, so one address cannot fill it.
        total = LoginTotalThrottle()
        if total.allow_request(request, view):
            return True
        self.total = total
        return False

    def wait(self) -> float | None:
        return self.total.wait() if self.total else super().wait()


class PasswordChangeThrottle(SimpleRateThrottle):
    scope = "auth_password_change"

    def get_cache_key(self, request, view) -> str | None:
        if not request.user.is_authenticated:
            return None
        return self.cache_format % {"scope": self.scope, "ident": request.user.pk}
