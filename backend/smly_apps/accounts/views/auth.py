from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.db import transaction
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.accounts.dataclasses.request.auth import (
    ChangePasswordRequest,
    IdentifierRequest,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    ResetPasswordRequest,
    VerifyOtpRequest,
)
from smly_apps.accounts.exceptions import Unauthorized
from smly_apps.accounts.models import OtpChallenge, User, UserSession
from smly_apps.accounts.otp import OtpService
from smly_apps.accounts.serializers.request.auth import check_password_strength
from smly_apps.accounts.sessions import SessionService
from smly_apps.accounts.views.profile import user_data
from smly_apps.audit.writer import record_audit
from smly_apps.common.responses import success_response

Purpose = OtpChallenge.Purpose


class AuthView:
    data_challenge = "If the details are valid, a code has been sent"
    data_login = "Signed in successfully"
    data_refresh = "Token refreshed successfully"
    data_logout = "Signed out successfully"
    data_reset = "Password reset successfully"
    data_changed = "Password changed successfully"

    def register_extract(self, params: RegisterRequest) -> Response:
        return self._challenge(
            Purpose.REGISTER,
            params.identifier,
            pending_name=params.name,
            pending_password=make_password(params.password),
        )

    def send_otp_extract(self, params: IdentifierRequest) -> Response:
        return self._challenge(Purpose.LOGIN, params.identifier)

    def forgot_password_extract(self, params: IdentifierRequest) -> Response:
        return self._challenge(Purpose.RESET_PASSWORD, params.identifier)

    def verify_otp_extract(self, params: VerifyOtpRequest) -> Response:
        challenge = self._consume(params.challenge_id, params.code, (Purpose.REGISTER, Purpose.LOGIN))
        with transaction.atomic():
            if challenge.purpose == Purpose.REGISTER:
                user = self._create_registered_user(challenge)
            else:
                user = self._existing_user(challenge)
                self._mark_verified(user, challenge.identifier)
            return self._signed_in(user, params.device_name, method="otp")

    def login_extract(self, params: LoginRequest) -> Response:
        user = User.get_by_identifier(params.identifier)
        if user is None:
            make_password(params.password)  # same work as a real check
            raise Unauthorized()
        if not (user.check_password(params.password) and user.is_active):
            record_audit(action="login_failed", entity=user)
            raise Unauthorized()
        with transaction.atomic():
            return self._signed_in(user, params.device_name, method="password")

    def refresh_extract(self, params: RefreshRequest) -> Response:
        return success_response(self.data_refresh, SessionService.rotate(params.refresh_token))

    def logout_extract(self, user: User, session_id: str) -> Response:
        with transaction.atomic():
            UserSession.revoke(UserSession.objects.filter(user=user, pk=session_id))
            record_audit(action="logout", entity=user, actor=user)
        return success_response(self.data_logout)

    def reset_password_extract(self, params: ResetPasswordRequest) -> Response:
        challenge = self._consume(params.challenge_id, params.code, (Purpose.RESET_PASSWORD,))
        with transaction.atomic():
            user = self._existing_user(challenge)
            user.set_password(params.new_password)
            self._mark_verified(user, challenge.identifier)
            user.save()
            UserSession.revoke(UserSession.objects.filter(user=user))
            record_audit(action="password_reset", entity=user, actor=user)
        return success_response(self.data_reset)

    def change_password_extract(self, params: ChangePasswordRequest, user: User, session_id: str) -> Response:
        if not user.check_password(params.current_password):
            raise ValidationError({"current_password": "The current password is wrong"})
        check_password_strength(params.new_password, user)
        with transaction.atomic():
            user.set_password(params.new_password)
            user.save()
            UserSession.revoke(UserSession.objects.filter(user=user).exclude(pk=session_id))
            record_audit(action="password_changed", entity=user, actor=user)
        return success_response(self.data_changed)

    def _challenge(self, purpose: str, identifier: str, **pending) -> Response:
        challenge = OtpService.issue(purpose, identifier, **pending)
        data = {"challengeId": str(challenge.id), "expiresIn": settings.OTP_EXPIRY_SECONDS}
        return success_response(self.data_challenge, data, status.HTTP_200_OK)

    def _signed_in(self, user: User, device_name: str, method: str) -> Response:
        user.last_login = timezone.now()
        user.save(update_fields=["last_login", "updated_at"])
        tokens = SessionService.start(user, device_name)
        record_audit(action="login", entity=user, actor=user, new_values={"method": method})
        return success_response(self.data_login, {**tokens, "user": user_data(user)})

    @staticmethod
    def _consume(challenge_id, code: str, purposes: tuple) -> OtpChallenge:
        challenge = OtpService.consume(challenge_id, code, purposes)
        if challenge is None:
            raise ValidationError(Constants.otp_invalid)
        return challenge

    @staticmethod
    def _create_registered_user(challenge: OtpChallenge) -> User:
        # Registration grants no role: access comes only from an invitation or an admin.
        if User.get_by_identifier(challenge.identifier) or not challenge.pending_password:
            raise ValidationError(Constants.otp_invalid)
        field = "email" if "@" in challenge.identifier else "phone"
        user = User(name=challenge.pending_name, password=challenge.pending_password, **{field: challenge.identifier})
        AuthView._mark_verified(user, challenge.identifier)
        user.save()
        record_audit(action="user_registered", entity=user, actor=user)
        return user

    @staticmethod
    def _existing_user(challenge: OtpChallenge) -> User:
        if challenge.user is None or not challenge.user.is_active:
            raise ValidationError(Constants.otp_invalid)
        return challenge.user

    @staticmethod
    def _mark_verified(user: User, identifier: str) -> None:
        field = "email_verified_at" if "@" in identifier else "phone_verified_at"
        if getattr(user, field) is None:
            setattr(user, field, timezone.now())
            if user.pk:
                user.save(update_fields=[field, "updated_at"])
