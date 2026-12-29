"""Charge categories and maintenance plans."""
from django.db import transaction
from django.http import Http404
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from smly.constants import Constants
from smly_apps.audit.writer import record_audit
from smly_apps.common.exceptions import Conflict
from smly_apps.common.pagination import GetAll, apply_list_params, paginate
from smly_apps.common.responses import success_response
from smly_apps.common.tenancy import TenantScope
from smly_apps.finance.models import Fund
from smly_apps.finance.views.common import money_rows
from smly_apps.maintenance.dataclasses.request import CreateCategoryRequest, CreatePlanRequest
from smly_apps.maintenance.models import ChargeCategory, LateFee, MaintenancePlan, PlanCharge
from smly_apps.maintenance.views.common import find
from smly_apps.organizations.views.common import apply_changes
from smly_apps.units.models import Flat
from smly_apps.units.views.common import lock_society

CATEGORY_COLUMNS = {
    "id": "categoryId",
    "society_id": "societyId",
    "name": "name",
    "description": "description",
    "is_active": "isActive",
}
PLAN_COLUMNS = {
    "id": "planId",
    "society_id": "societyId",
    "name": "name",
    "fund_id": "fundId",
    "issue_day": "issueDay",
    "due_days": "dueDays",
    "applies_to": "appliesTo",
    "flat_types": "flatTypes",
    "late_fee_type": "lateFeeType",
    "late_fee_value": "lateFeeValue",
    "late_fee_repeat": "lateFeeRepeat",
    "grace_days": "graceDays",
    "auto_generate": "autoGenerate",
    "is_active": "isActive",
}


def _audit_scope(row) -> dict:
    return {"organization_id": row.organization_id, "society_id": row.society_id}


class CategoryView:
    data_get = "Data fetched successfully"
    data_create = "Category created successfully"
    data_update = "Category updated successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope) -> Response:
        queryset = apply_list_params(
            ChargeCategory.objects.for_scope(scope).order_by("name", "pk"), params, search_fields=("name",)
        )
        rows, meta = paginate(queryset.values(*CATEGORY_COLUMNS), params)
        return success_response(self.data_get, {"data": money_rows(rows, CATEGORY_COLUMNS, params.values), **meta})

    def create_extract(self, params: CreateCategoryRequest, scope: TenantScope, actor) -> Response:
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            category = ChargeCategory.objects.create(
                society=society, name=params.name, description=params.description
            )
            record_audit(
                action="charge_category_created", entity=category, actor=actor,
                new_values={"name": category.name}, **_audit_scope(category),
            )
        return success_response(self.data_create, self._data(category), status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, category_id: int) -> Response:
        with transaction.atomic():
            lock_society(scope, find(ChargeCategory, scope, category_id).society_id)
            category = find(ChargeCategory, scope, category_id)
            if changes.get("is_active") is False:
                if PlanCharge.objects.filter(category=category, plan__is_active=True).exists():
                    raise Conflict(Constants.category_in_use)
            apply_changes(category, changes, actor, "charge_category_updated", **_audit_scope(category))
        return success_response(self.data_update, self._data(category))

    @staticmethod
    def _data(category: ChargeCategory) -> dict:
        rows = list(ChargeCategory.objects.filter(pk=category.pk).values(*CATEGORY_COLUMNS))
        return money_rows(rows, CATEGORY_COLUMNS)[0]


def plan_rows(rows: list, values: str = "") -> list:
    """Adds the charges and listed flats to rows of `PLAN_COLUMNS`."""
    ids = [row["id"] for row in rows]
    charges: dict = {pk: [] for pk in ids}
    for charge in PlanCharge.objects.filter(plan_id__in=ids).select_related("category").order_by("pk"):
        charges[charge.plan_id].append(
            {
                "categoryId": charge.category_id, "categoryName": charge.category.name,
                "basis": charge.basis, "rate": f"{charge.rate:.2f}",
            }
        )
    flats: dict = {pk: [] for pk in ids}
    listed = MaintenancePlan.flats.through.objects.filter(maintenanceplan_id__in=ids).order_by("flat_id")
    for plan_id, flat_id in listed.values_list("maintenanceplan_id", "flat_id"):
        flats[plan_id].append(flat_id)
    data = money_rows(rows, PLAN_COLUMNS, values)
    if not values:
        for row, item in zip(rows, data):
            item.update(charges=charges[row["id"]], flatIds=flats[row["id"]])
    return data


class PlanView:
    data_get = "Data fetched successfully"
    data_create = "Plan created successfully"
    data_update = "Plan updated successfully"

    def get_all_extract(self, params: GetAll, scope: TenantScope) -> Response:
        queryset = apply_list_params(
            MaintenancePlan.objects.for_scope(scope).order_by("name", "pk"), params, search_fields=("name",)
        )
        rows, meta = paginate(queryset.values(*PLAN_COLUMNS), params)
        return success_response(self.data_get, {"data": plan_rows(rows, params.values), **meta})

    def get_extract(self, scope: TenantScope, plan_id: int) -> Response:
        return success_response(self.data_get, self._data(find(MaintenancePlan, scope, plan_id)))

    def create_extract(self, params: CreatePlanRequest, scope: TenantScope, actor) -> Response:
        values = dict(params.values)
        with transaction.atomic():
            society = lock_society(scope, params.society_id)
            charges, flat_ids = values.pop("charges"), values.pop("flat_ids", [])
            plan = MaintenancePlan(society=society, **values)
            self._check(plan, charges, flat_ids)
            plan.save()
            self._set_charges(plan, charges)
            plan.flats.set(flat_ids)
            record_audit(
                action="maintenance_plan_created", entity=plan, actor=actor,
                new_values=self._data(plan), **_audit_scope(plan),
            )
        return success_response(self.data_create, self._data(plan), status.HTTP_201_CREATED)

    def update_extract(self, changes: dict, scope: TenantScope, actor, plan_id: int) -> Response:
        changes = dict(changes)
        with transaction.atomic():
            lock_society(scope, find(MaintenancePlan, scope, plan_id).society_id)
            plan = find(MaintenancePlan, scope, plan_id)
            before = self._data(plan)
            charges, flat_ids = changes.pop("charges", None), changes.pop("flat_ids", None)
            for field, value in changes.items():
                setattr(plan, field, value)
            kept = list(plan.charges.values("category_id", "basis", "rate"))
            listed = list(plan.flats.values_list("pk", flat=True))
            self._check(plan, kept if charges is None else charges, listed if flat_ids is None else flat_ids)
            plan.save()
            if charges is not None:
                plan.charges.all().delete()
                self._set_charges(plan, charges)
            if flat_ids is not None:
                plan.flats.set(flat_ids)
            after = self._data(plan)
            if after != before:
                changed = [key for key in after if after[key] != before[key]]
                record_audit(
                    action="maintenance_plan_updated", entity=plan, actor=actor,
                    old_values={key: before[key] for key in changed},
                    new_values={key: after[key] for key in changed}, **_audit_scope(plan),
                )
        return success_response(self.data_update, self._data(plan))

    @staticmethod
    def _check(plan: MaintenancePlan, charges: list, flat_ids: list) -> None:
        """The plan as it would be saved. Everything named must belong to the plan's society."""
        fund = Fund.objects.filter(pk=plan.fund_id, society_id=plan.society_id).first()
        if fund is None:
            raise Http404
        category_ids = [charge["category_id"] for charge in charges]
        categories = list(ChargeCategory.objects.filter(pk__in=category_ids, society_id=plan.society_id))
        if len(categories) != len(category_ids):
            raise Http404
        flats = Flat.objects.filter(pk__in=flat_ids, society_id=plan.society_id)
        if flats.count() != len(set(flat_ids)):
            raise Http404
        if plan.is_active:
            if not fund.is_active:
                raise Conflict(Constants.fund_inactive)
            if not all(category.is_active for category in categories):
                raise Conflict(Constants.category_inactive)
        if plan.applies_to == MaintenancePlan.AppliesTo.FLAT_TYPES and not plan.flat_types:
            raise ValidationError({"flat_types": "Name the flat types"})
        if plan.applies_to == MaintenancePlan.AppliesTo.FLATS and not flat_ids:
            raise ValidationError({"flat_ids": "List the flats"})
        if plan.late_fee_type != LateFee.Type.NONE and not plan.late_fee_value > 0:
            raise ValidationError({"late_fee_value": "Give the late fee"})
        if plan.late_fee_type == LateFee.Type.PERCENT and plan.late_fee_value > 100:
            raise ValidationError({"late_fee_value": "A percentage cannot be over 100"})

    @staticmethod
    def _set_charges(plan: MaintenancePlan, charges: list) -> None:
        for charge in charges:
            PlanCharge.objects.create(society=plan.society, plan=plan, **charge)

    @staticmethod
    def _data(plan: MaintenancePlan) -> dict:
        return plan_rows(list(MaintenancePlan.objects.filter(pk=plan.pk).values(*PLAN_COLUMNS)))[0]
