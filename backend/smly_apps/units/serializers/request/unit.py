from decimal import Decimal

from rest_framework import serializers

from smly_apps.organizations.serializers.request.organization import ChangesSerializer
from smly_apps.units.dataclasses.request import CreateUnitRequest, ImportRequest
from smly_apps.units.labels import LabelField

PARENT_FIELDS = ("society_id", "building_id", "wing_id", "floor_id")


def _id(**kwargs) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=1, **kwargs)


def floor_number(**kwargs) -> serializers.IntegerField:
    return serializers.IntegerField(min_value=-10, max_value=200, **kwargs)


def area(**kwargs) -> serializers.DecimalField:
    return serializers.DecimalField(
        max_digits=10, decimal_places=2, min_value=Decimal("0.01"), allow_null=True, required=False, **kwargs
    )


class CreateUnitSerializer(serializers.Serializer):
    def create(self, validated_data: dict) -> CreateUnitRequest:
        return CreateUnitRequest(fields=validated_data)


class CreateBuildingSerializer(CreateUnitSerializer):
    society_id = _id()
    name = LabelField(max_length=100)


class CreateWingSerializer(CreateUnitSerializer):
    building_id = _id()
    name = LabelField(max_length=100)


class CreateFloorSerializer(CreateUnitSerializer):
    building_id = _id()
    wing_id = _id(required=False)
    number = floor_number()
    name = serializers.CharField(max_length=100, required=False, allow_blank=True)


class CreateFlatSerializer(CreateUnitSerializer):
    floor_id = _id()
    number = LabelField(max_length=20)
    flat_type = serializers.CharField(max_length=50, required=False, allow_blank=True)
    area_sqft = area()


class UpdateUnitSerializer(ChangesSerializer):
    is_active = serializers.BooleanField(required=False)

    def validate(self, attrs: dict) -> dict:
        moved = [name for name in PARENT_FIELDS if name in self.initial_data]
        if moved:
            raise serializers.ValidationError({name: "A record cannot be moved" for name in moved})
        return super().validate(attrs)


class UpdateBuildingSerializer(UpdateUnitSerializer):
    name = LabelField(max_length=100, required=False)


class UpdateWingSerializer(UpdateUnitSerializer):
    name = LabelField(max_length=100, required=False)


class UpdateFloorSerializer(UpdateUnitSerializer):
    number = floor_number(required=False)
    name = serializers.CharField(max_length=100, required=False, allow_blank=True)


class UpdateFlatSerializer(UpdateUnitSerializer):
    number = LabelField(max_length=20, required=False)
    confirm = serializers.BooleanField(required=False)
    flat_type = serializers.CharField(max_length=50, required=False, allow_blank=True)
    area_sqft = area()


class ImportSerializer(serializers.Serializer):
    society_id = _id()
    file = serializers.FileField()
    dry_run = serializers.BooleanField(required=False, default=False)

    def create(self, validated_data: dict) -> ImportRequest:
        return ImportRequest(**validated_data)


class ImportRowSerializer(serializers.Serializer):
    """One row of an import file."""

    building = LabelField(max_length=100)
    wing = LabelField(max_length=100, required=False, allow_blank=True, default="")
    floor = floor_number()
    flat_number = LabelField(max_length=20)
    flat_type = serializers.CharField(max_length=50, required=False, allow_blank=True, default="")
    area_sqft = area(default=None)
