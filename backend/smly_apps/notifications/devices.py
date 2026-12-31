"""Registering a phone for push: small enough to keep in one file."""
from django.db import transaction
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.request import Request
from rest_framework.response import Response

from smly_apps.accounts.sessions import SESSION_CLAIM
from smly_apps.common.responses import success_response
from smly_apps.common.serializer_validations import SerializerValidations
from smly_apps.common.swagger import envelope
from smly_apps.notifications.models import Device


PER_PERSON = 10


class RegisterDeviceSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=300)
    platform = serializers.ChoiceField(choices=Device.Platform.values)

    def create(self, validated_data: dict) -> dict:
        return validated_data


class RemoveDeviceSerializer(serializers.Serializer):
    token = serializers.CharField(max_length=300)

    def create(self, validated_data: dict) -> dict:
        return validated_data


@SerializerValidations(serializer=RegisterDeviceSerializer).validate
def _register(request: Request) -> Response:
    with transaction.atomic():
        # A phone belongs to whoever signed in on it last.
        Device.objects.update_or_create(
            token=request.params["token"],
            defaults={
                "user": request.user,
                "session_id": request.auth[SESSION_CLAIM],
                "platform": request.params["platform"],
            },
        )
        # The newest few; reinstalls and old phones drop off.
        kept = Device.objects.filter(user=request.user).order_by("-updated_at", "-pk")
        Device.objects.filter(pk__in=list(kept.values_list("pk", flat=True)[PER_PERSON:])).delete()
    return success_response("Device registered")


def _remove(request: Request) -> Response:
    # Read from the body although DELETE usually takes the query string: tokens stay out of logs.
    serializer = RemoveDeviceSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    Device.objects.filter(user=request.user, token=serializer.validated_data["token"]).delete()
    return success_response("Device removed")


class DeviceController:
    @extend_schema(
        methods=["POST"], request=RegisterDeviceSerializer, responses=envelope("DeviceSaved"), tags=["notifications"]
    )
    @extend_schema(
        methods=["DELETE"], request=RemoveDeviceSerializer, responses=envelope("DeviceRemoved"),
        tags=["notifications"],
    )
    @api_view(["POST", "DELETE"])
    @permission_classes([IsAuthenticated])
    def collection(request: Request) -> Response:
        return _register(request) if request.method == "POST" else _remove(request)
