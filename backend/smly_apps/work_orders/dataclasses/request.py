import datetime as dt
from dataclasses import dataclass
from decimal import Decimal


@dataclass
class CreateWorkOrderRequest:
    society_id: int
    title: str
    description: str
    budget: Decimal
    place: str = ""
    complaint_id: int | None = None
    start_date: dt.date | None = None
    due_date: dt.date | None = None


@dataclass
class AssignRequest:
    staff_id: int | None = None
    provider_id: int | None = None
    note: str = ""


@dataclass
class NoteRequest:
    note: str = ""


@dataclass
class WorkExpenseRequest:
    category_id: int
    fund_id: int
    amount: Decimal
    description: str
    expense_date: dt.date | None = None
    vendor: str = ""
    confirm: bool = False
