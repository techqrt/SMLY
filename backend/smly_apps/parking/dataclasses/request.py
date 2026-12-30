import datetime as dt
from dataclasses import dataclass


@dataclass
class CreateSlotRequest:
    society_id: int
    number: str
    slot_type: str
    place: str


@dataclass
class AllocateRequest:
    slot_id: int
    flat_id: int
    resident_vehicle_id: int | None
    starts_on: dt.date | None
