import datetime as dt
from dataclasses import dataclass


@dataclass
class CreateGateRequest:
    society_id: int
    name: str
    description: str = ""


@dataclass
class CreateGuardRequest:
    society_id: int
    name: str
    phone: str
    joined_on: dt.date | None = None
    staff_type: str = "guard"


@dataclass
class CreateShiftRequest:
    guard_id: int
    gate_id: int
    date: dt.date
    start_time: dt.time
    end_time: dt.time
    repeat_until: dt.date | None = None


@dataclass
class CheckInRequest:
    photo: object


@dataclass
class CreateIncidentRequest:
    society_id: int
    kind: str
    title: str
    description: str
    place: str = ""
    gate_id: int | None = None
    occurred_at: dt.datetime | None = None


@dataclass
class HidePhotoRequest:
    reason: str


@dataclass
class ResolveRequest:
    resolution: str


@dataclass
class PhotoRequest:
    file: object


@dataclass
class CreateHandoverRequest:
    shift_id: int
    notes: str


@dataclass
class DashboardRequest:
    society_id: int | None = None
