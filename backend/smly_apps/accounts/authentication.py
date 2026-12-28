from drf_spectacular.contrib.rest_framework_simplejwt import SimpleJWTScheme
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed

from smly_apps.accounts.models import UserSession
from smly_apps.accounts.sessions import SESSION_CLAIM


class SessionJWTAuthentication(JWTAuthentication):
    """An access token is only good while its session is, so revoking takes effect at once."""

    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        session_id = validated_token.get(SESSION_CLAIM)
        if not session_id or not UserSession.active_for(user).filter(pk=session_id).exists():
            raise AuthenticationFailed("Session has ended")
        return user


class SessionJWTScheme(SimpleJWTScheme):
    target_class = "smly_apps.accounts.authentication.SessionJWTAuthentication"
