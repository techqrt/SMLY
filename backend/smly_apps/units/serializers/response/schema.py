"""Response shapes, used for the API schema."""
from rest_framework import serializers


class UnitData(serializers.Serializer):
    societyId = serializers.IntegerField()
    isActive = serializers.BooleanField()
    createdAt = serializers.DateTimeField()


class BuildingData(UnitData):
    buildingId = serializers.IntegerField()
    name = serializers.CharField()


class WingData(UnitData):
    wingId = serializers.IntegerField()
    name = serializers.CharField()
    buildingId = serializers.IntegerField()
    buildingName = serializers.CharField()


class FloorData(UnitData):
    floorId = serializers.IntegerField()
    number = serializers.IntegerField()
    name = serializers.CharField()
    buildingId = serializers.IntegerField()
    buildingName = serializers.CharField()
    wingId = serializers.IntegerField(allow_null=True)
    wingName = serializers.CharField(allow_null=True)


class FlatData(UnitData):
    flatId = serializers.IntegerField()
    number = serializers.CharField()
    flatType = serializers.CharField()
    areaSqft = serializers.FloatField(allow_null=True)
    floorId = serializers.IntegerField()
    floorNumber = serializers.IntegerField()
    buildingId = serializers.IntegerField()
    buildingName = serializers.CharField()
    wingId = serializers.IntegerField(allow_null=True)
    wingName = serializers.CharField(allow_null=True)


class ImportData(serializers.Serializer):
    dryRun = serializers.BooleanField()
    buildings = serializers.IntegerField()
    wings = serializers.IntegerField()
    floors = serializers.IntegerField()
    flats = serializers.IntegerField()
