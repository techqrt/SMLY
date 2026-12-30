import datetime as dt
from dataclasses import dataclass


@dataclass
class CreateVisitRequest:
    flat_id: int
    name: str = ""
    phone: str = ""
    purpose: str = ""
    people: int = 1
    gate_id: int | None = None
    code: str = ""
    confirm: bool = False


@dataclass
class VerifyCodeRequest:
    society_id: int
    code: str


@dataclass
class HideRequest:
    reason: str


@dataclass
class UploadRequest:
    file: object


@dataclass
class CreateInvitationRequest:
    flat_id: int
    name: str
    valid_until: dt.datetime
    valid_from: dt.datetime | None = None
    phone: str = ""
    single_use: bool = True


@dataclass
class StatisticsRequest:
    society_id: int | None = None
    from_date: dt.date | None = None
    to_date: dt.date | None = None
