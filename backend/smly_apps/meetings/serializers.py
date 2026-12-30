from rest_framework import serializers

from smly_apps.common.pagination import get_all_serializer
from smly_apps.community.serializers.request.posts import WallClockField
from smly_apps.organizations.serializers.request.organization import ChangesSerializer

SORT = {"startsAt": "starts_at", "createdAt": "created_at"}
FILTERS = {"societyId": "society_id__exact"}
MeetingList = get_all_serializer("MeetingListSerializer", SORT, FILTERS)


def _ids() -> serializers.ListField:
    return serializers.ListField(child=serializers.IntegerField(min_value=1), max_length=5000, required=False)


class _Plain(serializers.Serializer):
    def create(self, validated_data: dict) -> dict:
        return validated_data


class CreateMeetingSerializer(_Plain):
    society_id = serializers.IntegerField(min_value=1)
    title = serializers.CharField(max_length=150)
    agenda = serializers.CharField(max_length=5000)
    place = serializers.CharField(max_length=150)
    starts_at = WallClockField()
    ends_at = WallClockField(required=False, allow_null=True, default=None)
    all_residents = serializers.BooleanField(required=False, default=False)
    resident_ids = _ids()

    def validate(self, attrs: dict) -> dict:
        attrs.setdefault("resident_ids", [])
        return attrs


class UpdateMeetingSerializer(ChangesSerializer):
    title = serializers.CharField(max_length=150, required=False)
    agenda = serializers.CharField(max_length=5000, required=False)
    place = serializers.CharField(max_length=150, required=False)
    starts_at = WallClockField(required=False)
    ends_at = WallClockField(required=False, allow_null=True)
    all_residents = serializers.BooleanField(required=False)
    resident_ids = _ids()


class MinutesSerializer(_Plain):
    minutes = serializers.CharField(max_length=20000)


class AmendmentSerializer(_Plain):
    note = serializers.CharField(max_length=2000)


class UploadSerializer(_Plain):
    file = serializers.FileField()


class MeetingRowData(serializers.Serializer):
    meetingId = serializers.IntegerField()
    societyId = serializers.IntegerField()
    title = serializers.CharField()
    place = serializers.CharField()
    startsAt = serializers.DateTimeField()
    endsAt = serializers.DateTimeField(allow_null=True)
    cancelledAt = serializers.DateTimeField(allow_null=True)
    minutesPublishedAt = serializers.DateTimeField(allow_null=True)


class AmendmentData(serializers.Serializer):
    note = serializers.CharField()
    at = serializers.DateTimeField()


class MeetingFileData(serializers.Serializer):
    fileId = serializers.IntegerField()
    name = serializers.CharField()
    contentType = serializers.CharField()
    size = serializers.IntegerField()


class InviteeData(serializers.Serializer):
    residentId = serializers.IntegerField()
    name = serializers.CharField()


class MeetingData(MeetingRowData):
    agenda = serializers.CharField()
    allResidents = serializers.BooleanField()
    minutes = serializers.CharField()
    amendments = AmendmentData(many=True)
    files = MeetingFileData(many=True)
    invitees = InviteeData(many=True)


class MeetingLinkData(serializers.Serializer):
    url = serializers.CharField()
    expiresIn = serializers.IntegerField()
