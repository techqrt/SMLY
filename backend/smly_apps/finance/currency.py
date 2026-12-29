"""Amounts carry no currency of their own, so a society with a ledger or bills cannot change it."""
from smly.constants import Constants
from smly_apps.common.exceptions import Conflict
from smly_apps.finance.models import Expense, LedgerEntry
from smly_apps.maintenance.models import Bill
from smly_apps.organizations.models import Society
from smly_apps.organizations.settings_registry import effective_settings


def _has_money(society_ids: list) -> bool:
    return any(model.objects.filter(society_id__in=society_ids).exists() for model in (LedgerEntry, Bill, Expense))


def check_society_currency(society: Society, new_settings: dict) -> None:
    """Call with the society row locked."""
    before = effective_settings(society.organization.settings, society.settings)["currency"]
    after = effective_settings(society.organization.settings, new_settings)["currency"]
    if before != after and _has_money([society.pk]):
        raise Conflict(Constants.currency_fixed)


def check_organization_currency(organization, new_settings: dict) -> None:
    """An organization's currency is the default of every society without its own."""
    before = effective_settings(organization.settings)["currency"]
    if effective_settings(new_settings)["currency"] == before:
        return
    societies = Society.objects.select_for_update().filter(organization=organization).order_by("pk")
    inheriting = [society.pk for society in societies if "currency" not in society.settings]
    if _has_money(inheriting):
        raise Conflict(Constants.currency_fixed)
