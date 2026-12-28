from drf_spectacular.utils import extend_schema
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.accounts.serializers.response.auth import SessionData
from smly_apps.accounts.sessions import SESSION_CLAIM
from smly_apps.accounts.views.session import SessionView
from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of

TAGS = ["auth"]
SORT_FIELDS = {"createdAt": "created_at", "lastUsedAt": "last_used_at"}
SessionListSerializer = get_all_serializer("SessionListSerializer", sort_fields=SORT_FIELDS)


class SessionController:
    @extend_schema(
        parameters=SwaggerPage.get_all_parameters(sort_fields=tuple(SORT_FIELDS)),
        responses=envelope("Sessions", page_of("Session", SessionData)),
        tags=TAGS,
    )
    @api_view(["GET"])
    @permission_classes([IsAuthenticated])
    @SerializerValidations(serializer=SessionListSerializer).validate
    def get_all(request: Request) -> Response:
        return SessionView().get_all_extract(
            params=request.params, user=request.user, session_id=request.auth[SESSION_CLAIM]
        )

    @extend_schema(responses=envelope("SessionRevoke"), tags=TAGS)
    @api_view(["DELETE"])
    @permission_classes([IsAuthenticated])
    def revoke(request: Request, session_id) -> Response:
        return SessionView().revoke_extract(user=request.user, session_id=session_id)
