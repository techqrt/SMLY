from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.accounts.serializers.request.auth import UpdateProfileSerializer
from smly_apps.accounts.serializers.response.auth import MembershipData, PermissionData, ProfileData, UserData
from smly_apps.common.swagger import envelope
from smly_apps.accounts.views.profile import ProfileView
from smly_apps.common.serializer_validations import SerializerValidations

TAGS = ["auth"]


class ProfileController:
    @extend_schema(responses=envelope("Profile", ProfileData()), tags=TAGS)
    @api_view(["GET"])
    @permission_classes([IsAuthenticated])
    def get(request: Request) -> Response:
        return ProfileView().get_extract(user=request.user)

    @extend_schema(request=UpdateProfileSerializer, responses=envelope("ProfileUpdate", UserData()), tags=TAGS)
    @api_view(["PUT", "PATCH"])
    @permission_classes([IsAuthenticated])
    @SerializerValidations(serializer=UpdateProfileSerializer).validate
    def update(request: Request) -> Response:
        return ProfileView().update_extract(params=request.params, user=request.user)

    @extend_schema(
        responses=envelope("Roles", serializers.ListField(child=MembershipData())), tags=TAGS
    )
    @api_view(["GET"])
    @permission_classes([IsAuthenticated])
    def roles(request: Request) -> Response:
        return ProfileView().roles_extract(user=request.user)

    @extend_schema(
        responses=envelope("Permissions", serializers.ListField(child=PermissionData())), tags=TAGS
    )
    @api_view(["GET"])
    @permission_classes([IsAuthenticated])
    def permissions(request: Request) -> Response:
        return ProfileView().permissions_extract(user=request.user)
