import datetime as dt
from dataclasses import dataclass


@dataclass
class CreateStaffRequest:
    name: str
    staff_type: str
    society_id: int | None = None
    phone: str = ""
    joined_on: dt.date | None = None
