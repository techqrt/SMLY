import datetime as dt
from dataclasses import dataclass
from decimal import Decimal


@dataclass
class CreateCategoryRequest:
    society_id: int
    name: str


@dataclass
class CreateAssetRequest:
    society_id: int
    values: dict


@dataclass
class ScheduleRequest:
    title: str
    due_on: dt.date
    every_months: int | None
    note: str
    work_order_id: int | None


@dataclass
class DoneRequest:
    done_on: dt.date | None
    done_by: str
    note: str
    cost: Decimal | None
    work_order_id: int | None


@dataclass
class CreateItemRequest:
    society_id: int
    values: dict


@dataclass
class StockRequest:
    quantity: Decimal
    note: str
    asset_id: int | None


@dataclass
class CancelJobRequest:
    stop_series: bool


@dataclass
class AdjustRequest:
    quantity: Decimal
    note: str
