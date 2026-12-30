from drf_spectacular.utils import extend_schema
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.accounts.serializers.request.auth import (
    ChangePasswordSerializer,
    IdentifierSerializer,
    LoginSerializer,
    RefreshSerializer,
    RegisterSerializer,
    ResetPasswordSerializer,
    VerifyOtpSerializer,
)
from smly_apps.accounts.serializers.response.auth import ChallengeData, LoginData, TokenData
from smly_apps.common.swagger import envelope
from smly_apps.accounts.sessions import SESSION_CLAIM
from smly_apps.accounts.throttles import (
    IdentifierThrottle,
    IpThrottle,
    LoginThrottle,
    PasswordChangeThrottle,
)
from smly_apps.accounts.views.auth import AuthView
from smly_apps.common.serializer_validations import SerializerValidations

TAGS = ["auth"]
ChallengeResponse = envelope("Challenge", ChallengeData())
LoginResponse = envelope("Login", LoginData())
TokenResponse = envelope("Token", TokenData())
MessageResponse = envelope("Message")


def public_endpoint(serializer, response, throttles: tuple = (IpThrottle,)):
    """A POST anyone may call. No authenticator, so a stale token cannot block signing in."""

    def decorate(func):
        func = SerializerValidations(serializer=serializer).validate(func)
        func = throttle_classes(throttles)(func)
        func = permission_classes([AllowAny])(func)
        func = authentication_classes([])(func)
        func = api_view(["POST"])(func)
        return extend_schema(request=serializer, responses=response, tags=TAGS, auth=[])(func)

    return decorate


ACCOUNT_THROTTLES = (IpThrottle, IdentifierThrottle)
LOGIN_THROTTLES = (IpThrottle, LoginThrottle)


class AuthController:
    @public_endpoint(RegisterSerializer, ChallengeResponse, ACCOUNT_THROTTLES)
    def register(request: Request) -> Response:
        return AuthView().register_extract(params=request.params)

    @public_endpoint(IdentifierSerializer, ChallengeResponse, ACCOUNT_THROTTLES)
    def send_otp(request: Request) -> Response:
        return AuthView().send_otp_extract(params=request.params)

    @public_endpoint(VerifyOtpSerializer, LoginResponse)
    def verify_otp(request: Request) -> Response:
        return AuthView().verify_otp_extract(params=request.params)

    @public_endpoint(LoginSerializer, LoginResponse, LOGIN_THROTTLES)
    def login(request: Request) -> Response:
        return AuthView().login_extract(params=request.params)

    @public_endpoint(RefreshSerializer, TokenResponse)
    def refresh_token(request: Request) -> Response:
        return AuthView().refresh_extract(params=request.params)

    @public_endpoint(IdentifierSerializer, ChallengeResponse, ACCOUNT_THROTTLES)
    def forgot_password(request: Request) -> Response:
        return AuthView().forgot_password_extract(params=request.params)

    @public_endpoint(ResetPasswordSerializer, MessageResponse)
    def reset_password(request: Request) -> Response:
        return AuthView().reset_password_extract(params=request.params)

    @extend_schema(request=None, responses=MessageResponse, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([IsAuthenticated])
    def logout(request: Request) -> Response:
        return AuthView().logout_extract(user=request.user, session_id=request.auth[SESSION_CLAIM])

    @extend_schema(request=ChangePasswordSerializer, responses=MessageResponse, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([IsAuthenticated])
    @throttle_classes([PasswordChangeThrottle])
    @SerializerValidations(serializer=ChangePasswordSerializer).validate
    def change_password(request: Request) -> Response:
        return AuthView().change_password_extract(
            params=request.params, user=request.user, session_id=request.auth[SESSION_CLAIM]
        )
