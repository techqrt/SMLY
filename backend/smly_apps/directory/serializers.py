from rest_framework import serializers

from smly_apps.common.pagination import get_all_serializer
from smly_apps.directory.models import EmergencyContact
from smly_apps.organizations.serializers.request.organization import ChangesSerializer

CONTACT_PHONE = r"^(?=(?:\D*\d){3})[0-9+\-() ]{3,20}$"  # 100, 108 and 112 are three digits
SORT = {"name": "name", "createdAt": "created_at"}
FILTERS = {"societyId": "society_id__exact", "kind": "kind__iexact"}
ContactList = get_all_serializer("EmergencyContactListSerializer", SORT, FILTERS)


class DirectoryQuerySerializer(serializers.Serializer):
    society_id = serializers.IntegerField(min_value=1)

    def create(self, validated_data: dict) -> dict:
        return validated_data


class CreateContactSerializer(serializers.Serializer):
    society_id = serializers.IntegerField(min_value=1)
    name = serializers.CharField(max_length=150)
    kind = serializers.ChoiceField(choices=EmergencyContact.Kind.values)
    phone = serializers.RegexField(CONTACT_PHONE)
    notes = serializers.CharField(max_length=300, required=False, allow_blank=True, default="")

    def create(self, validated_data: dict) -> dict:
        return validated_data


class UpdateContactSerializer(ChangesSerializer):
    name = serializers.CharField(max_length=150, required=False)
    kind = serializers.ChoiceField(choices=EmergencyContact.Kind.values, required=False)
    phone = serializers.RegexField(CONTACT_PHONE, required=False)
    notes = serializers.CharField(max_length=300, required=False, allow_blank=True)
    is_active = serializers.BooleanField(required=False)


class ContactData(serializers.Serializer):
    contactId = serializers.IntegerField()
    societyId = serializers.IntegerField()
    name = serializers.CharField()
    kind = serializers.CharField()
    phone = serializers.CharField()
    notes = serializers.CharField()
    isActive = serializers.BooleanField()


class DirectoryStaffData(serializers.Serializer):
    name = serializers.CharField()
    staffType = serializers.CharField()
    phone = serializers.CharField()


class DirectoryProviderData(serializers.Serializer):
    providerId = serializers.IntegerField()
    businessName = serializers.CharField()
    phone = serializers.CharField()
    services = serializers.ListField(child=serializers.CharField())


class DirectoryData(serializers.Serializer):
    emergencyContacts = ContactData(many=True)
    staff = DirectoryStaffData(many=True)
    providers = DirectoryProviderData(many=True)
