"""One view for buildings, wings, floors and flats; a `Resource` says how they differ."""
from collections.abc import Callable
from dataclasses import dataclass

from django.db import models, transaction
from django.http import Http404
from django.utils import timezone
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.amenities.models import HELD, AmenityBooking
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.mapper import map_rows
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.maintenance.models import Bill
from smly_apps.organizations.views.common import apply_changes
from smly_apps.parking.models import ParkingAllocation
from smly_apps.residents.access import visible_flats
from smly_apps.units.models import Building, Flat, Floor, Wing
from smly_apps.units.views.common import lock_society

COMMON_COLUMNS = {"society_id": "societyId", "is_active": "isActive", "created_at": "createdAt"}
BUILDING_COLUMNS = {"id": "buildingId", "name": "name", **COMMON_COLUMNS}
WING_COLUMNS = {
    "id": "wingId",
    "name": "name",
    "building_id": "buildingId",
    "building__name": "buildingName",
    **COMMON_COLUMNS,
}
FLOOR_COLUMNS = {
    "id": "floorId",
    "number": "number",
    "name": "name",
    "building_id": "buildingId",
    "building__name": "buildingName",
    "wing_id": "wingId",
    "wing__name": "wingName",
    **COMMON_COLUMNS,
}
FLAT_COLUMNS = {
    "id": "flatId",
    "number": "number",
    "flat_type": "flatType",
    "area_sqft": "areaSqft",
    "floor_id": "floorId",
    "floor__number": "floorNumber",
    "building_id": "buildingId",
    "building__name": "buildingName",
    "wing_id": "wingId",
    "wing__name": "wingName",
    **COMMON_COLUMNS,
}


def _find(model: type[models.Model], scope: TenantScope, pk: int) -> models.Model:
    instance = model.objects.for_scope(scope).filter(pk=pk).first()
    if instance is None:
        raise Http404
    return instance


def _require_active(*parents: models.Model | None) -> None:
    if any(parent is not None and not parent.is_active for parent in parents):
        raise Conflict(Constants.parent_inactive)


def _require_no_direct_floors(building: Building) -> None:
    if building.floors.filter(wing__isnull=True, is_active=True).exists():
        raise Conflict(Constants.building_has_floors)


def _require_wing_rule(building: Building, wing: Wing | None) -> None:
    if wing is None and building.wings.filter(is_active=True).exists():
        raise Conflict(Constants.building_has_wings)


def _building_parents(scope: TenantScope, fields: dict) -> dict:
    return {}


def _wing_parents(scope: TenantScope, fields: dict) -> dict:
    building = _find(Building, scope, fields.pop("building_id"))
    _require_active(building)
    _require_no_direct_floors(building)
    return {"building": building}


def _floor_parents(scope: TenantScope, fields: dict) -> dict:
    building = _find(Building, scope, fields.pop("building_id"))
    wing_id = fields.pop("wing_id", None)
    wing = _find(Wing, scope, wing_id) if wing_id else None
    if wing and wing.building_id != building.pk:
        raise ValidationError({"wing_id": "This wing is in another building"})
    _require_active(building, wing)
    _require_wing_rule(building, wing)
    return {"building": building, "wing": wing}


def _flat_parents(scope: TenantScope, fields: dict) -> dict:
    floor = _find(Floor, scope, fields.pop("floor_id"))
    _require_active(floor)
    return {"floor": floor, "building": floor.building, "wing": floor.wing}


def _check_wing_reactivation(wing: Wing) -> None:
    _require_active(wing.building)
    _require_no_direct_floors(wing.building)


def _check_floor_reactivation(floor: Floor) -> None:
    _require_active(floor.building, floor.wing)
    _require_wing_rule(floor.building, floor.wing)


def _require_free(flat: Flat, confirmed: bool) -> None:
    if flat.occupancies.filter(end_date__isnull=True).exists():
        raise Conflict(Constants.flat_occupied)
    if ParkingAllocation.objects.filter(flat=flat, ended_at__isnull=True).exists():
        raise Conflict(Constants.flat_has_parking)
    if AmenityBooking.objects.filter(flat=flat, status__in=HELD, ends_at__gt=timezone.now()).exists():
        raise Conflict(Constants.flat_has_bookings)
    unpaid = Bill.objects.filter(flat=flat, status__in=(Bill.Status.UNPAID, Bill.Status.PART_PAID)).count()
    if unpaid and not confirmed:
        raise Conflict(f"This flat has unpaid bills ({unpaid}). Send confirm=true to deactivate it anyway")


@dataclass(frozen=True)
class Resource:
    model: type
    label: str
    columns: dict
    ordering: tuple
    search_fields: tuple
    parent_field: str
    """The request field that locates the society when creating."""
    parents: Callable
    children: tuple = ()
    check_reactivation: Callable = lambda instance: None
    visible: Callable | None = None
    """(scope, user) -> what the caller may read, when that is more than their scope."""
    in_use: Callable = lambda instance, confirmed: None
    """Raises when something outside the structure still depends on the record."""


BUILDING = Resource(
    Building, "Building", BUILDING_COLUMNS, ("name",), ("name",), "society_id", _building_parents,
    children=("wings", "floors"),
)
WING = Resource(
    Wing, "Wing", WING_COLUMNS, ("building__name", "name"), ("name",), "building_id", _wing_parents,
    children=("floors",), check_reactivation=_check_wing_reactivation,
)
FLOOR = Resource(
    Floor, "Floor", FLOOR_COLUMNS, ("building__name", "wing__name", "number"), ("name",), "building_id",
    _floor_parents, children=("flats",), check_reactivation=_check_floor_reactivation,
)
FLAT = Resource(
    Flat, "Flat", FLAT_COLUMNS, ("building__name", "wing__name", "floor__number", "number"), ("number",),
    "floor_id", _flat_parents, check_reactivation=lambda flat: _require_active(flat.floor),
    visible=visible_flats, in_use=_require_free,
)
PARENT_MODELS = {"building_id": Building, "floor_id": Floor}


class UnitView:
    data_get = "Data fetched successfully"

    def __init__(self, resource: Resource) -> None:
        self.resource = resource

    def get_all_extract(self, params: GetAll, scope: TenantScope, user) -> Response:
        queryset = apply_list_params(
            self._readable(scope, user).order_by(*self.resource.ordering, "pk"),
            params,
            search_fields=self.resource.search_fields,
        )
        rows, meta = paginate(queryset.values(*self.resource.columns), params)
        data = map_rows(rows, self.resource.columns, params.values)
        return success_response(self.data_get, {"data": data, **meta})

    def get_extract(self, scope: TenantScope, user, pk: int) -> Response:
        instance = self._readable(scope, user).filter(pk=pk).first()
        if instance is None:
            raise Http404
        return success_response(self.data_get, self._data(instance))

    def _readable(self, scope: TenantScope, user) -> models.QuerySet:
        if self.resource.visible:
            return self.resource.visible(scope, user)
        return self.resource.model.objects.for_scope(scope)

    def create_extract(self, fields: dict, scope: TenantScope, actor) -> Response:
        fields = dict(fields)
        with transaction.atomic():
            society = lock_society(scope, self._society_id(scope, fields))
            parents = self.resource.parents(scope, fields)
            fields.pop("society_id", None)
            instance = self.resource.model.objects.create(society=society, **parents, **fields)
            values = {**fields, **{name: parent.pk for name, parent in parents.items() if parent}}
            self._audit("created", instance, actor, new_values=values)
        message = f"{self.resource.label} created successfully"
        return success_response(message, self._data(instance), status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, pk: int) -> Response:
        changes = dict(changes)
        confirmed = changes.pop("confirm", False)
        with transaction.atomic():
            instance = self._locked(scope, pk)
            if changes.get("is_active") is False and instance.is_active:
                self._require_no_children(instance, confirmed)
            if changes.get("is_active") is True and not instance.is_active:
                self.resource.check_reactivation(instance)
            apply_changes(
                instance, changes, actor, f"{self.resource.model._meta.model_name}_updated", **self._scope(instance)
            )
        return success_response(f"{self.resource.label} updated successfully", self._data(instance))

    def delete_extract(self, confirmed: bool, scope: TenantScope, actor, pk: int) -> Response:
        with transaction.atomic():
            instance = self._locked(scope, pk)
            if instance.is_active:
                self._require_no_children(instance, confirmed)
                apply_changes(
                    instance,
                    {"is_active": False},
                    actor,
                    f"{self.resource.model._meta.model_name}_deactivated",
                    **self._scope(instance),
                )
        return success_response(f"{self.resource.label} deactivated successfully")

    def _society_id(self, scope: TenantScope, fields: dict) -> int:
        name = self.resource.parent_field
        if name == "society_id":
            return fields[name]
        return _find(PARENT_MODELS[name], scope, fields[name]).society_id

    def _locked(self, scope: TenantScope, pk: int) -> models.Model:
        """Locks the society first, then reads the record again."""
        lock_society(scope, _find(self.resource.model, scope, pk).society_id)
        return _find(self.resource.model, scope, pk)

    def _require_no_children(self, instance: models.Model, confirmed: bool) -> None:
        self.resource.in_use(instance, confirmed)
        if any(getattr(instance, name).filter(is_active=True).exists() for name in self.resource.children):
            raise Conflict(Constants.has_active_children)

    def _data(self, instance: models.Model) -> dict:
        rows = self.resource.model.objects.filter(pk=instance.pk).values(*self.resource.columns)
        return map_rows(list(rows), self.resource.columns)[0]

    def _audit(self, verb: str, instance: models.Model, actor, **values) -> None:
        record_audit(
            action=f"{self.resource.model._meta.model_name}_{verb}",
            entity=instance,
            actor=actor,
            **self._scope(instance),
            **values,
        )

    @staticmethod
    def _scope(instance: models.Model) -> dict:
        return {"organization_id": instance.organization_id, "society_id": instance.society_id}
