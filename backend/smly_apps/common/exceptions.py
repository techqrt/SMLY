import logging

from django.core.exceptions import (
    PermissionDenied,
    RequestDataTooBig,
    TooManyFieldsSent,
    ValidationError as ModelValidationError,
)
from django.db import IntegrityError
from django.db.models import ProtectedError
from django.http import Http404, HttpRequest, JsonResponse
from rest_framework import exceptions, status
from rest_framework.response import Response
from rest_framework.views import exception_handler

from smly.constants import Constants
from smly_apps.common.responses import error_body

logger = logging.getLogger(__name__)


class Conflict(exceptions.APIException):
    status_code = status.HTTP_409_CONFLICT
    default_detail = Constants.conflict

MESSAGES = {
    status.HTTP_400_BAD_REQUEST: Constants.validation_error,
    status.HTTP_401_UNAUTHORIZED: Constants.authentication_error,
    status.HTTP_403_FORBIDDEN: Constants.forbidden,
    status.HTTP_404_NOT_FOUND: Constants.not_found,
    status.HTTP_409_CONFLICT: Constants.conflict,
    status.HTTP_413_REQUEST_ENTITY_TOO_LARGE: Constants.too_large,
    status.HTTP_429_TOO_MANY_REQUESTS: Constants.too_many,
}


def api_exception_handler(exc: Exception, context: dict) -> Response:
    """Turns every exception raised inside an API view into the error envelope."""
    if isinstance(exc, ModelValidationError):
        exc = exceptions.ValidationError(getattr(exc, "message_dict", None) or exc.messages)
    if isinstance(exc, (IntegrityError, ProtectedError)):
        logger.warning("Integrity conflict: %s", type(exc).__name__)
        return _error(status.HTTP_409_CONFLICT, [Constants.conflict])

    if isinstance(exc, (RequestDataTooBig, TooManyFieldsSent)):
        return _error(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, [Constants.too_large])

    response = exception_handler(exc, context)
    if response is None:
        logger.error("Unhandled exception", exc_info=exc)
        return _error(status.HTTP_500_INTERNAL_SERVER_ERROR, [Constants.server_error])

    if isinstance(exc, (Http404, PermissionDenied)):
        response.data = error_body(MESSAGES[response.status_code], [MESSAGES[response.status_code]])
        return response

    detail = response.data.get("detail") if isinstance(response.data, dict) else None
    errors = [detail] if detail else [response.data]
    response.data = error_body(MESSAGES.get(response.status_code, Constants.request_error), errors)
    return response


def _error(status_code: int, error: list) -> Response:
    message = MESSAGES.get(status_code, Constants.server_error)
    return Response(error_body(message, error), status=status_code)


def not_found_handler(request: HttpRequest, exception: Exception) -> JsonResponse:
    return JsonResponse(error_body(Constants.not_found, [Constants.not_found]), status=404)


def server_error_handler(request: HttpRequest) -> JsonResponse:
    return JsonResponse(error_body(Constants.server_error, [Constants.server_error]), status=500)
