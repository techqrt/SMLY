import datetime as dt
from dataclasses import dataclass


@dataclass
class CreateAmenityRequest:
    society_id: int
    values: dict


@dataclass
class AvailabilityRequest:
    date: dt.date


@dataclass
class MoveRequest:
    date: dt.date
    start_time: dt.time
    end_time: dt.time


@dataclass
class BookRequest:
    amenity_id: int
    flat_id: int
    date: dt.date
    start_time: dt.time
    end_time: dt.time


@dataclass
class ReasonRequest:
    reason: str = ""
