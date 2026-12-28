from collections.abc import Callable, Mapping
from functools import wraps

from rest_framework.exceptions import ValidationError
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.serializers import Serializer


class SerializerValidations:
    """Validates a request and puts the resulting dataclass on `request.params`.

    GET and DELETE read the decoded query string; other methods read the body only.
    """

    def __init__(self, serializer: type[Serializer]) -> None:
        self.serializer = serializer

    def validate(self, func: Callable) -> Callable:
        @wraps(func)
        def validator(request: Request, *args, **kwargs) -> Response:
            serializer = self.serializer(data=self._input(request))
            serializer.is_valid(raise_exception=True)
            params = serializer.create(dict(serializer.validated_data))
            self._add_request_context(request, params)
            request.params = params
            return func(request, *args, **kwargs)

        return validator

    @staticmethod
    def _input(request: Request) -> Mapping:
        if request.method in ("GET", "DELETE"):
            return request.query_params.dict()
        if not isinstance(request.data, Mapping):
            raise ValidationError(["The request body must be an object"])
        return request.data

    @staticmethod
    def _add_request_context(request: Request, params: object) -> None:
        # Identity always comes from authentication, never from client input.
        if hasattr(params, "user_id"):
            params.user_id = request.user.pk
        if hasattr(params, "present_url"):
            params.present_url = request.build_absolute_uri()
