from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from smly_apps.accounts.identifiers import normalize_phone
from smly_apps.attendance.models import DomesticWorker
from smly_apps.common.pagination import get_all_serializer
from smly_apps.community.serializers.request.posts import WallClockField
from smly_apps.organizations.serializers.request.organization import ChangesSerializer

STAFF_SORT = {"inAt": "in_at", "name": "staff__name"}
STAFF_FILTERS = {"societyId": "society_id__exact", "staffId": "staff_id__exact"}
StaffList = get_all_serializer("StaffAttendanceListSerializer", STAFF_SORT, STAFF_FILTERS)
WORKER_SORT = {"name": "name", "createdAt": "created_at"}
WORKER_FILTERS = {"societyId": "society_id__exact", "kind": "kind__iexact"}
WorkerList = get_all_serializer("WorkerListSerializer", WORKER_SORT, WORKER_FILTERS)
ENTRY_SORT = {"inAt": "in_at"}
EntryList = get_all_serializer("WorkerEntryListSerializer", ENTRY_SORT, {})


def _id(**kwargs) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, **kwargs)


class _Plain(serializers.Serializer):
    def create(self, validated_data: dict) -> dict:
        return validated_data


class RosterQuerySerializer(_Plain):
    society_id = _id()


class MarkInSerializer(_Plain):
    staff_id = _id()


class AddWorkerSerializer(_Plain):
    flat_id = _id()
    name = serializers.CharField(max_length=150)
    phone = serializers.CharField(max_length=20)
    kind = serializers.ChoiceField(choices=DomesticWorker.Kind.values)

    def validate_phone(self, value: str) -> str:
        try:
            return normalize_phone(value)
        except DjangoValidationError as error:
            raise serializers.ValidationError(error.messages) from None


class RemoveWorkerSerializer(_Plain):
    flat_id = _id()


class BlockWorkerSerializer(_Plain):
    flat_id = _id(required=False, allow_null=True, default=None)


class CheckOutSerializer(_Plain):
    out_at = WallClockField(required=False, allow_null=True, default=None)


class CorrectAttendanceSerializer(ChangesSerializer):
    in_at = WallClockField(required=False)
    out_at = WallClockField(required=False, allow_null=True)  # null marks them in again


class UpdateWorkerSerializer(ChangesSerializer):
    name = serializers.CharField(max_length=150, required=False)
    kind = serializers.ChoiceField(choices=DomesticWorker.Kind.values, required=False)


class PhotoSerializer(_Plain):
    photo = serializers.FileField()


class AttendanceData(serializers.Serializer):
    attendanceId = serializers.IntegerField()
    societyId = serializers.IntegerField()
    staffId = serializers.IntegerField()
    name = serializers.CharField()
    staffType = serializers.CharField()
    day = serializers.DateField()
    inAt = serializers.DateTimeField()
    outAt = serializers.DateTimeField(allow_null=True)


class RosterData(serializers.Serializer):
    staffId = serializers.IntegerField()
    name = serializers.CharField()
    staffType = serializers.CharField()
    inside = serializers.BooleanField()


class WorkerFlatData(serializers.Serializer):
    flatId = serializers.IntegerField()
    flat = serializers.CharField()
    blocked = serializers.BooleanField()


class WorkerData(serializers.Serializer):
    workerId = serializers.IntegerField()
    societyId = serializers.IntegerField()
    name = serializers.CharField()
    phone = serializers.CharField()
    kind = serializers.CharField()
    hasPhoto = serializers.BooleanField()
    blocked = serializers.BooleanField()
    inside = serializers.BooleanField()
    flats = WorkerFlatData(many=True)


class RemovedData(serializers.Serializer):
    workerId = serializers.IntegerField()
    flatId = serializers.IntegerField()


class WorkerEntryData(serializers.Serializer):
    entryId = serializers.IntegerField()
    workerId = serializers.IntegerField()
    inAt = serializers.DateTimeField()
    outAt = serializers.DateTimeField(allow_null=True)


class HasPhotoData(serializers.Serializer):
    hasPhoto = serializers.BooleanField()


class PhotoLinkData(serializers.Serializer):
    url = serializers.CharField()
    expiresIn = serializers.IntegerField()
