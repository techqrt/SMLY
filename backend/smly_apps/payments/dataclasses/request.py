from dataclasses import dataclass
from decimal import Decimal


@dataclass
class AccountRequest:
    society_id: int
    key_id: str
    key_secret: str = ""
    webhook_secret: str = ""
    is_active: bool = True


@dataclass
class SocietyQueryRequest:
    society_id: int


@dataclass
class InitiateRequest:
    bill_id: int


@dataclass
class VerifyRequest:
    transaction_id: int
    razorpay_payment_id: str
    razorpay_signature: str


@dataclass
class RefundRequest:
    transaction_id: int
    reason: str
    amount: Decimal | None = None


@dataclass
class ReconcileRunRequest:
    society_id: int
    year: int
    month: int
