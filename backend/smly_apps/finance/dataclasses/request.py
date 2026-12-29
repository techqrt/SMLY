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
