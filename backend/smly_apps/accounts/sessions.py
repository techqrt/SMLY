from django.db import transaction
from django.utils import timezone
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings
from rest_framework_simplejwt.tokens import RefreshToken

from smly.constants import Constants
from smly_apps.accounts.exceptions import Unauthorized
from smly_apps.accounts.models import User, UserSession
from smly_apps.audit.writer import record_audit
from smly_apps.common.middleware import request_context

SESSION_CLAIM = "sid"


class SessionService:
    @staticmethod
    def start(user: User, device_name: str = "") -> dict:
        context = request_context.get()
        session = UserSession(
            user=user,
            device_name=device_name,
            user_agent=context.user_agent,
            ip_address=context.ip_address,
            expires_at=timezone.now() + api_settings.REFRESH_TOKEN_LIFETIME,
        )
        refresh = RefreshToken.for_user(user)
        refresh[SESSION_CLAIM] = str(session.id)
        session.refresh_jti = refresh[api_settings.JTI_CLAIM]
        session.save()
        return SessionService._tokens(refresh, session)

    @staticmethod
    def rotate(raw_token: str) -> dict:
        try:
            refresh = RefreshToken(raw_token)
        except TokenError as error:
            raise Unauthorized(Constants.refresh_token_invalid) from error

        with transaction.atomic():
            session = (
                UserSession.objects.select_for_update(of=("self",))
                .select_related("user")
                .filter(pk=refresh.get(SESSION_CLAIM), revoked_at__isnull=True, expires_at__gt=timezone.now())
                .first()
            )
            tokens = SessionService._next_tokens(session, refresh) if session else None
        # Raised outside the transaction so that revoking a reused session is kept.
        if tokens is None:
            raise Unauthorized(Constants.refresh_token_invalid)
        return tokens

    @staticmethod
    def _next_tokens(session: UserSession, refresh: RefreshToken) -> dict | None:
        if not session.user.is_active or str(session.user_id) != str(refresh[api_settings.USER_ID_CLAIM]):
            return None
        if refresh[api_settings.JTI_CLAIM] != session.refresh_jti:
            UserSession.revoke(UserSession.objects.filter(pk=session.pk))
            record_audit(action="refresh_token_reused", entity=session, actor=session.user)
            return None
        refresh.set_jti()
        refresh.set_exp()
        refresh.set_iat()
        session.refresh_jti = refresh[api_settings.JTI_CLAIM]
        session.last_used_at = timezone.now()
        session.expires_at = timezone.now() + api_settings.REFRESH_TOKEN_LIFETIME
        session.save(update_fields=["refresh_jti", "last_used_at", "expires_at"])
        return SessionService._tokens(refresh, session)

    @staticmethod
    def _tokens(refresh: RefreshToken, session: UserSession) -> dict:
        return {
            "accessToken": str(refresh.access_token),
            "refreshToken": str(refresh),
            "sessionId": str(session.id),
        }
