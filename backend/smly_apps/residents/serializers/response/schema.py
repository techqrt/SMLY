"""Response shapes, used for the API schema."""
from rest_framework import serializers


class FlatResidentData(serializers.Serializer):
    """What a resident sees about the others in their flat."""

    name = serializers.CharField()
    relation = serializers.CharField()
    livesHere = serializers.BooleanField()


class OccupancyData(FlatResidentData):
    occupancyId = serializers.IntegerField()
    residentId = serializers.IntegerField()
    phone = serializers.CharField(allow_null=True)
    email = serializers.CharField(allow_null=True)
    flatId = serializers.IntegerField()
    flatNumber = serializers.CharField()
    buildingName = serializers.CharField()
    wingName = serializers.CharField(allow_null=True)
    startDate = serializers.DateField()
    endDate = serializers.DateField(allow_null=True)
    sponsorId = serializers.IntegerField(allow_null=True)
    canApproveVisitors = serializers.BooleanField()
    canPayBills = serializers.BooleanField()


class ResidentData(serializers.Serializer):
    residentId = serializers.IntegerField()
    userId = serializers.IntegerField()
    name = serializers.CharField()
    phone = serializers.CharField(allow_null=True)
    email = serializers.CharField(allow_null=True)
    societyId = serializers.IntegerField()
    emergencyContactName = serializers.CharField()
    emergencyContactPhone = serializers.CharField()
    isActive = serializers.BooleanField()
    createdAt = serializers.DateTimeField()
    occupancies = OccupancyData(many=True)


class SummaryData(serializers.Serializer):
    societyId = serializers.IntegerField()
    totalFlats = serializers.IntegerField()
    rented = serializers.IntegerField()
    ownerOccupied = serializers.IntegerField()
    vacant = serializers.IntegerField()
