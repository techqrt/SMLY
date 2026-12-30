import datetime as dt
from dataclasses import dataclass
from decimal import Decimal


@dataclass
class CreateCategoryRequest:
    society_id: int
    name: str
    description: str = ""


@dataclass
class CreatePlanRequest:
    society_id: int
    values: dict


@dataclass
class CreateBillRequest:
    flat_id: int
    fund_id: int
    lines: list
    period: dt.date | None = None
    due_date: dt.date | None = None
    notes: str = ""


@dataclass
class GenerateRequest:
    society_id: int
    month: dt.date
    plan_id: int | None = None
    dry_run: bool = False
    rebill_cancelled: bool = False


@dataclass
class SocietyRequest:
    society_id: int


@dataclass
class ReasonRequest:
    reason: str


@dataclass
class AdjustmentRequest:
    bill_id: int
    amount: Decimal
    kind: str
    reason: str


@dataclass
class PaymentRequest:
    amount: Decimal
    method: str
    paid_on: dt.date | None = None
    reference: str = ""
    confirm: bool = False


@dataclass
class ReversePaymentRequest:
    reason: str
    entry_date: dt.date | None = None


@dataclass
class SummaryRequest:
    society_id: int | None = None
    from_date: dt.date | None = None
    to_date: dt.date | None = None


@dataclass
class CancelMonthRequest:
    plan_id: int
    month: dt.date
    reason: str
