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


@dataclass
class CreateServiceRequest:
    category_id: int
    name: str
    description: str = ""
    price: Decimal | None = None
    price_unit: str = "visit"
