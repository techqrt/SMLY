from rest_framework import serializers

from smly_apps.accounts.serializers.request.auth import IdentifierSerializer
from smly_apps.residents.dataclasses.request import CreateInvitationRequest
from smly_apps.residents.models import Invitation
from smly_apps.staff.models import Staff


def _id() -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, required=False)


class CreateInvitationSerializer(IdentifierSerializer):
    """resident: flat_id, relation. family: flat_id (staff also give resident_id). staff: society_id, staff_type."""

    kind = serializers.ChoiceField(choices=Invitation.Kind.values)
    name = serializers.CharField(max_length=150)
    flat_id = _id()
    relation = serializers.ChoiceField(choices=["owner", "tenant"], required=False)
    lives_here = serializers.BooleanField(required=False, default=True)
    resident_id = _id()
    can_approve_visitors = serializers.BooleanField(required=False, default=False)
    can_pay_bills = serializers.BooleanField(required=False, default=False)
    society_id = _id()
    staff_type = serializers.ChoiceField(choices=Staff.Type.values, required=False)

    REQUIRED = {"resident": ("flat_id", "relation"), "family": ("flat_id",), "staff": ("society_id", "staff_type")}

    def validate(self, attrs: dict) -> dict:
        attrs = super().validate(attrs)
        missing = [field for field in self.REQUIRED[attrs["kind"]] if not attrs.get(field)]
        if missing:
            raise serializers.ValidationError({field: "This field is required." for field in missing})
        if attrs.get("relation") == "tenant" and not attrs["lives_here"]:
            raise serializers.ValidationError({"lives_here": "A tenant lives in the flat"})
        return attrs

    def create(self, validated_data: dict) -> CreateInvitationRequest:
        return CreateInvitationRequest(**validated_data)
