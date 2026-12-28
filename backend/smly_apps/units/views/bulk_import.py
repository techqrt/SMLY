"""Creates buildings, wings, floors and flats from a file: all of it or nothing."""
from django.db import transaction
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly_apps.audit.writer import record_audit
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.units.dataclasses.request import ImportRequest
from smly_apps.units.import_file import read_rows
from smly_apps.units.models import Building, Flat, Floor, Wing
from smly_apps.units.serializers.request.unit import ImportRowSerializer
from smly_apps.units.views.common import lock_society

MAX_ERRORS = 100


class ImportPlan:
    """What the society has, plus what the file adds. Unsaved objects are the additions."""

    def __init__(self, society) -> None:
        self.society = society
        buildings = list(Building.objects.filter(society=society))
        wings = list(Wing.objects.filter(society=society).select_related("building"))
        floors = list(Floor.objects.filter(society=society).select_related("building", "wing"))
        flats = Flat.objects.filter(society=society).select_related("building", "wing")
        self.buildings = {self._key(item.name): item for item in buildings}
        self.wings = {(self._key(item.building.name), self._key(item.name)): item for item in wings}
        self.floors = {self._floor_key(item.building, item.wing, item.number): item for item in floors}
        self.flats = {self._flat_key(item.building, item.wing, item.number) for item in flats}
        self.with_wings = {self._key(item.building.name) for item in wings if item.is_active}
        self.with_floors = {self._key(item.building.name) for item in floors if item.is_active and not item.wing}
        self.new: dict = {Building: [], Wing: [], Floor: [], Flat: []}

    def add(self, row: dict) -> str:
        """Plans one flat. Returns why the row is bad, or an empty string."""
        name, wing_name = self._key(row["building"]), self._key(row["wing"])
        if wing_name and name in self.with_floors:
            return "This building has floors without wings, so leave wing blank"
        if not wing_name and name in self.with_wings:
            return "This building has wings, so name the wing"

        building = self.buildings.get(name) or Building(society=self.society, name=row["building"])
        wing = None
        if wing_name:
            wing = self.wings.get((name, wing_name)) or Wing(
                society=self.society, building=building, name=row["wing"]
            )
        floor_key = self._floor_key(building, wing, row["floor"])
        floor = self.floors.get(floor_key) or Floor(
            society=self.society, building=building, wing=wing, number=row["floor"]
        )
        if any(item is not None and not item.is_active for item in (building, wing, floor)):
            return "The building, wing or floor is deactivated"
        flat_key = self._flat_key(building, wing, row["flat_number"])
        if flat_key in self.flats:
            return "This flat already exists or is repeated in the file"

        self._keep(self.buildings, name, building)
        if wing:
            self._keep(self.wings, (name, wing_name), wing)
            self.with_wings.add(name)
        else:
            self.with_floors.add(name)
        self._keep(self.floors, floor_key, floor)
        self.flats.add(flat_key)
        self.new[Flat].append(
            Flat(
                society=self.society,
                building=building,
                wing=wing,
                floor=floor,
                number=row["flat_number"],
                flat_type=row["flat_type"],
                area_sqft=row["area_sqft"],
            )
        )
        return ""

    def save(self) -> None:
        for model in (Building, Wing, Floor, Flat):
            for item in self.new[model]:
                item.save()

    def counts(self) -> dict:
        return {f"{model._meta.model_name}s": len(items) for model, items in self.new.items()}

    def _keep(self, known: dict, key, item) -> None:
        if key not in known:
            known[key] = item
            self.new[type(item)].append(item)

    @staticmethod
    def _key(name: str) -> str:
        return name.lower()

    def _floor_key(self, building: Building, wing: Wing | None, number: int) -> tuple:
        return (self._key(building.name), self._key(wing.name) if wing else "", number)

    def _flat_key(self, building: Building, wing: Wing | None, number: str) -> tuple:
        return (self._key(building.name), self._key(wing.name) if wing else "", self._key(number))


class BulkImportView:
    def import_extract(self, params: ImportRequest, scope: TenantScope, actor) -> Response:
        if params.society_id not in scope.society_ids:
            raise Http404  # before the file is read
        rows = read_rows(params.file)
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            plan = ImportPlan(society)
            errors = self._plan_rows(plan, rows)
            if errors:
                raise ValidationError({"rows": errors})
            counts = plan.counts()
            if not params.dry_run:
                plan.save()
                record_audit(
                    action="units_imported",
                    entity=society,
                    actor=actor,
                    organization_id=society.organization_id,
                    society_id=society.pk,
                    new_values=counts,
                )
        data = {"dryRun": params.dry_run, **counts}
        if params.dry_run:
            return success_response("The file is ready to import", data)
        return success_response("Units imported successfully", data, status.HTTP_201_CREATED)

    @staticmethod
    def _plan_rows(plan: ImportPlan, rows: list) -> list[str]:
        errors = []
        for number, values, problem in rows:
            if not problem:
                # An empty cell means "not given", so optional columns fall back to their default.
                serializer = ImportRowSerializer(data={key: value for key, value in values.items() if value != ""})
                if serializer.is_valid():
                    problem = plan.add(serializer.validated_data)
                else:
                    problem = "; ".join(f"{field}: {found[0]}" for field, found in serializer.errors.items())
            if problem:
                errors.append(f"Row {number}: {problem}")
                if len(errors) == MAX_ERRORS:
                    break
        return errors
