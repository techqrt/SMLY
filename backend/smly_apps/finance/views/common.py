from decimal import Decimal

from django.db.models import QuerySet

from smly_apps.common.mapper import map_rows

ENTRY_COLUMNS = {
    "id": "entryId",
    "society_id": "societyId",
    "fund_id": "fundId",
    "fund__name": "fundName",
    "amount": "amount",
    "balance_after": "balanceAfter",
    "entry_type": "entryType",
    "entry_date": "entryDate",
    "description": "description",
    "transfer_id": "transferId",
    "reverses_id": "reversesId",
    "reversed_by__id": "reversedById",
    "created_by__name": "createdBy",
    "created_at": "createdAt",
}


def money_rows(rows: list, columns: dict, values: str = "") -> list:
    """Like `map_rows`, with amounts written as strings instead of floats."""
    return [
        {key: f"{value:.2f}" if isinstance(value, Decimal) else value for key, value in row.items()}
        for row in map_rows(rows, columns, values)
    ]


def entry_rows(queryset: QuerySet) -> list:
    return money_rows(list(queryset.values(*ENTRY_COLUMNS)), ENTRY_COLUMNS)
