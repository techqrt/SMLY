from rest_framework import status
from rest_framework.exceptions import APIException


class Unauthorized(APIException):
    """A 401 that stays 401 on public endpoints, where DRF would otherwise answer 403."""

    status_code = status.HTTP_401_UNAUTHORIZED
    default_detail = "Invalid credentials"


class OtpLimit(APIException):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    default_detail = "Too many codes requested"
