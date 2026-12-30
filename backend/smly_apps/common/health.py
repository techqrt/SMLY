import logging

import redis
from django.conf import settings
from django.db import connections
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, authentication_classes, permission_classes
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response

from smly.constants import Constants

logger = logging.getLogger(__name__)


def database_is_up(alias: str, query: str = "SELECT 1") -> bool:
    try:
        with connections[alias].cursor() as cursor:
            cursor.execute(query)
        return True
    except Exception:
        logger.exception("Health check failed for the %s database", alias)
        return False


def redis_is_up() -> bool:
    try:
        with redis.Redis.from_url(settings.REDIS_URL, socket_connect_timeout=2, socket_timeout=2) as client:
            return bool(client.ping())
    except Exception:
        logger.exception("Redis health check failed")
        return False


class HealthController:
    @extend_schema(description="Database, archive database and Redis status", responses=OpenApiTypes.OBJECT, auth=[])
    @api_view(["GET", "HEAD"])  # some uptime monitors probe with HEAD
    @authentication_classes([])
    @permission_classes([AllowAny])
    def get(request: Request) -> Response:
        checks = {
            "database": database_is_up("default"),
            # The table too: a database that was never migrated answers a plain query.
            "archive": database_is_up("archive", "SELECT 1 FROM archived_records LIMIT 1"),
            "redis": redis_is_up(),
        }
        healthy = all(checks.values())
        body = {
            "status": healthy,
            "message": Constants.health_ok if healthy else Constants.health_failed,
            "data": {name: "up" if up else "down" for name, up in checks.items()},
        }
        return Response(body, status=200 if healthy else 503)
