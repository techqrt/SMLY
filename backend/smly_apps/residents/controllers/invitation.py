from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.common.pagination import get_all_serializer
from smly_apps.common.permissions import IsMember
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import SwaggerPage, envelope, page_of
from smly_apps.residents.serializers.request.invitation import CreateInvitationSerializer
from smly_apps.residents.serializers.response.schema import InvitationData
from smly_apps.residents.views.invitation import InvitationView

TAGS = ["invitations"]
FILTER_FIELDS = {"status": "state", "kind": "kind", "societyId": "society_id__exact"}
ListSerializer = get_all_serializer("InvitationListSerializer", {"createdAt": "created_at"}, FILTER_FIELDS)
InvitationResponse = envelope("Invitation", InvitationData())


@SerializerValidations(serializer=ListSerializer).validate
def _get_all(request: Request) -> Response:
    return InvitationView().get_all_extract(request.params, request.scope, request.user)


@SerializerValidations(serializer=CreateInvitationSerializer).validate
def _create(request: Request) -> Response:
    return InvitationView().create_extract(request.params, request.scope, request.user)


class InvitationController:
    """Open to members; the view limits each to what they manage or their own family."""

    @extend_schema(
        methods=["GET"],
        operation_id="users_invitations_list",
        parameters=SwaggerPage.get_all_parameters(("createdAt",), tuple(FILTER_FIELDS)),
        responses=envelope("Invitations", page_of("Invitation", InvitationData)),
        tags=TAGS,
    )
    @extend_schema(
        methods=["POST"], request=CreateInvitationSerializer,
        responses=SwaggerPage.response(response=InvitationResponse, status_code=201), tags=TAGS,
    )
    @api_view(["GET", "POST"])
    @permission_classes([IsMember])
    def collection(request: Request) -> Response:
        return _create(request) if request.method == "POST" else _get_all(request)

    @extend_schema(request=None, responses=InvitationResponse, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([IsMember])
    def resend(request: Request, invitation_id: int) -> Response:
        return InvitationView().resend_extract(request.scope, request.user, invitation_id)

    @extend_schema(request=None, responses=envelope("InvitationMessage"), tags=TAGS)
    @api_view(["POST"])
    @permission_classes([IsMember])
    def revoke(request: Request, invitation_id: int) -> Response:
        return InvitationView().revoke_extract(request.scope, request.user, invitation_id)

    @extend_schema(
        responses=envelope("MyInvitations", serializers.ListField(child=InvitationData())), tags=TAGS
    )
    @api_view(["GET"])
    @permission_classes([IsAuthenticated])
    def mine(request: Request) -> Response:
        return InvitationView().mine_extract(request.user)

    @extend_schema(request=None, responses=InvitationResponse, tags=TAGS)
    @api_view(["POST"])
    @permission_classes([IsAuthenticated])
    def accept(request: Request, invitation_id: int) -> Response:
        return InvitationView().accept_extract(request.user, invitation_id)
