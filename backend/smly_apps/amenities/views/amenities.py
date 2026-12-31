import datetime as dt

from django.db import transaction
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import ValidationError

from smly.constants import Constants
from smly_apps.amenities.access import full_societies, visible_amenities
from smly_apps.amenities.models import HELD, Amenity, AmenityBooking
from smly_apps.amenities.rules import SHAPE, misfits
from smly_apps.amenities.slots import free_times
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.models import Fund
from smly_apps.finance.views.common import money_rows
from smly_apps.maintenance.models import ChargeCategory
from smly_apps.organizations.dates import zone_of
from smly_apps.units.views.common import lock_society

COLUMNS = {
    "id": "amenityId",
    "society_id": "societyId",
    "name": "name",
    "description": "description",
    "opens_at": "opensAt",
    "closes_at": "closesAt",
    "capacity": "capacity",
    "max_minutes": "maxMinutes",
    "days_ahead": "daysAhead",
    "needs_approval": "needsApproval",
    "per_flat_limit": "perFlatLimit",
    "fee": "fee",
    "is_active": "isActive",
}
# Where the money goes is the society's business.
STAFF_COLUMNS = {**COLUMNS, "fund_id": "fundId", "category_id": "categoryId"}


def amenity_rows(ids: list, scope: TenantScope, values: str = "") -> list:
    full = full_societies(scope)
    found = {r["id"]: r for r in Amenity.objects.filter(pk__in=ids).values(*STAFF_COLUMNS)}
    result = []
    for pk in ids:
        row = found[pk]
        columns = STAFF_COLUMNS if row["society_id"] in full else COLUMNS
        result.append(money_rows([{name: row[name] for name in columns}], columns, values)[0])
    return result


def _check(amenity: Amenity) -> None:
    """The rules between fields, after the change has been applied."""
    if amenity.closes_at <= amenity.opens_at:
        raise ValidationError({"closes_at": "Closing must be after opening"})
    fund = Fund.objects.filter(pk=amenity.fund_id, society_id=amenity.society_id).first()
    if amenity.fund_id and fund is None:
        raise Http404
    if amenity.is_active and amenity.fee and fund and not fund.is_active:
        raise Conflict(Constants.fund_inactive)
    category = ChargeCategory.objects.filter(pk=amenity.category_id, society_id=amenity.society_id)
    if amenity.category_id and not category.exists():
        raise Http404
    if amenity.fee and not (amenity.fund_id and amenity.category_id):
        raise ValidationError({"fee": "A fee needs a fund and a charge category"})


def _audit(action: str, amenity: Amenity, actor, old: dict | None = None, new: dict | None = None) -> None:
    record_audit(
        action=action, entity=amenity, actor=actor, old_values=old, new_values=new,
        organization_id=amenity.organization_id, society_id=amenity.society_id,
    )


class AmenityView:
    data_get = "Data fetched successfully"
    data_create = "Amenity created successfully"
    data_update = "Amenity updated successfully"
    data_delete = "Amenity deactivated successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope, user):
        queryset = apply_list_params(
            visible_amenities(scope, user).order_by("name", "pk"), params, search_fields=("name",)
        )
        found, meta = paginate(queryset.values_list("pk", flat=True), params)
        return success_response(self.data_get, {"data": amenity_rows(found, scope, params.values), **meta})

    def get_extract(self, scope: TenantScope, user, amenity_id: int):
        self._visible(scope, user, amenity_id)
        return success_response(self.data_get, amenity_rows([amenity_id], scope)[0])

    def availability_extract(self, params, scope: TenantScope, user, amenity_id: int):
        amenity = self._visible(scope, user, amenity_id)
        zone = zone_of(amenity.society)
        opens = dt.datetime.combine(params.date, amenity.opens_at, zone)
        closes = dt.datetime.combine(params.date, amenity.closes_at, zone)
        held = AmenityBooking.objects.filter(
            amenity=amenity, status__in=HELD, starts_at__lt=closes, ends_at__gt=opens
        ).values_list("starts_at", "ends_at")
        data = {
            "amenityId": amenity.pk,
            "date": params.date,
            "opensAt": amenity.opens_at,
            "closesAt": amenity.closes_at,
            "free": [
                {"startTime": f"{a.astimezone(zone):%H:%M}", "endTime": f"{b.astimezone(zone):%H:%M}"}
                for a, b in free_times(list(held), amenity.capacity, opens, closes)
            ],
        }
        return success_response(self.data_get, data)

    def create_extract(self, params, scope: TenantScope, actor):
        """`scope` is narrowed to who may manage."""
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            amenity = Amenity(society=society, **params.values)
            _check(amenity)
            amenity.save()
            _audit("amenity_created", amenity, actor, new={"name": amenity.name, "fee": str(amenity.fee)})
        return success_response(self.data_create, amenity_rows([amenity.pk], scope)[0], status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, amenity_id: int, message: str = ""):
        with transaction.atomic():
            row = Amenity.objects.filter(pk=amenity_id, society_id__in=scope.society_ids).first()
            if row is None:
                raise Http404
            lock_society(scope, row.society_id)
            row.refresh_from_db()
            confirmed = changes.pop("confirm", False)
            old = {name: getattr(row, name) for name, value in changes.items() if getattr(row, name) != value}
            if old:
                shaped = any(name in SHAPE for name in old)
                before = misfits(row) if shaped else set()
                for name in old:
                    setattr(row, name, changes[name])
                _check(row)
                # Closing the amenity strands every booking, also ones that already broke a rule.
                closing = "is_active" in old and not row.is_active
                stranded = len(misfits(row) - (set() if closing else before)) if shaped else 0
                if stranded and not confirmed:
                    raise Conflict(
                        f"{stranded} upcoming booking(s) would no longer fit. They stay booked unless you "
                        "cancel them. Send confirm=true to save anyway"
                    )
                row.save()
                _audit(
                    "amenity_updated", row, actor,
                    old={name: str(value) for name, value in old.items()},
                    new={name: str(changes[name]) for name in old},
                )
        return success_response(message or self.data_update, amenity_rows([row.pk], scope)[0])

    @staticmethod
    def _visible(scope: TenantScope, user, amenity_id: int) -> Amenity:
        row = (
            visible_amenities(scope, user).select_related("society__organization").filter(pk=amenity_id).first()
        )
        if row is None:
            raise Http404
        return row
