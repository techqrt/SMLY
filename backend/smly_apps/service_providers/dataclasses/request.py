import datetime as dt
from dataclasses import dataclass
from decimal import Decimal


@dataclass
class CreateCategoryRequest:
    society_id: int
    name: str


@dataclass
class CreateProviderRequest:
    society_id: int
    business_name: str
    contact_person: str
    phone: str
    email: str = ""
    address: str = ""
    service_area: str = ""
    confirm: bool = False


@dataclass
class CreateServiceRequest:
    category_id: int
    name: str
    description: str = ""
    price: Decimal | None = None
    price_unit: str = "visit"


@dataclass
class CreateBookingRequest:
    service_id: int
    flat_id: int | None = None
    preferred_at: dt.datetime | None = None
    notes: str = ""


@dataclass
class AnswerRequest:
    quoted_price: Decimal | None = None
    reason: str = ""


@dataclass
class CompleteRequest:
    final_amount: Decimal | None = None


@dataclass
class BookingPaymentRequest:
    amount: Decimal
    method: str
    paid_on: dt.date | None = None
    confirm: bool = False


@dataclass
class HideReviewRequest:
    reason: str


@dataclass
class ReviewRequest:
    rating: int
    comment: str = ""


@dataclass
class CreateInvoiceRequest:
    provider_id: int
    number: str
    amount: Decimal
    description: str
    invoice_date: dt.date | None = None
    booking_id: int | None = None


@dataclass
class InvoiceExpenseRequest:
    category_id: int
    fund_id: int
    expense_date: dt.date | None = None


@dataclass
class InvoiceFileRequest:
    file: object
