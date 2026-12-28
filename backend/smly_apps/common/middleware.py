import logging
import uuid
from contextvars import ContextVar
from dataclasses import dataclass
from ipaddress import ip_address

from django.http import HttpRequest, HttpResponse


@dataclass(frozen=True)
class RequestContext:
    request_id: str = "-"
    ip_address: str | None = None
    user_agent: str = ""


request_context: ContextVar[RequestContext] = ContextVar("request_context", default=RequestContext())


class RequestContextMiddleware:
    def __init__(self, get_response) -> None:
        self.get_response = get_response

    def __call__(self, request: HttpRequest) -> HttpResponse:
        context = RequestContext(
            request_id=uuid.uuid4().hex,
            ip_address=self._client_ip(request),
            user_agent=request.headers.get("User-Agent", "")[:500],
        )
        token = request_context.set(context)
        try:
            response = self.get_response(request)
        finally:
            request_context.reset(token)
        response["X-Request-ID"] = context.request_id
        return response

    @staticmethod
    def _client_ip(request: HttpRequest) -> str | None:
        # Proxy headers are not trusted until the hosting setup is decided.
        try:
            return str(ip_address(request.META.get("REMOTE_ADDR", "")))
        except ValueError:
            return None


class RequestIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_context.get().request_id
        return True
