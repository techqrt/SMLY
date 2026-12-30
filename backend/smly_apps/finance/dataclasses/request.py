import datetime as dt
from dataclasses import dataclass
from decimal import Decimal


@dataclass
class CreateFundRequest:
    society_id: int
    name: str
    fund_type: str
    description: str = ""
    opening_balance: Decimal | None = None
    entry_date: dt.date | None = None


@dataclass
class OpeningBalanceRequest:
    amount: Decimal
    entry_date: dt.date | None = None
    description: str = ""


@dataclass
class TransferRequest:
    from_fund_id: int
    to_fund_id: int
    amount: Decimal
    reason: str
    transfer_date: dt.date | None = None


@dataclass
class ReverseRequest:
    reason: str
    entry_date: dt.date | None = None


@dataclass
class CreateIncomeRequest:
    fund_id: int
    amount: Decimal
    source: str
    method: str
    received_on: dt.date | None = None
    received_from: str = ""
    reference: str = ""
    notes: str = ""
    confirm: bool = False


@dataclass
class CreateCategoryRequest:
    society_id: int
    name: str
    description: str = ""


@dataclass
class CreateExpenseRequest:
    category_id: int
    fund_id: int
    amount: Decimal
    description: str
    expense_date: dt.date | None = None
    vendor: str = ""
    place: str = ""
    method: str = "other"
    reference: str = ""
    confirm: bool = False


@dataclass
class ReasonRequest:
    reason: str


@dataclass
class AttachmentRequest:
    file: object


@dataclass
class ReportRequest:
    society_id: int | None = None
    from_date: dt.date | None = None
    to_date: dt.date | None = None
    as_of: dt.date | None = None
