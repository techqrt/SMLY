from dataclasses import dataclass, field
import datetime as dt


@dataclass
class CreateResidentRequest:
    flat_id: int
    name: str
    identifier: str
    relation: str
    lives_here: bool = True
    start_date: dt.date | None = None
    emergency: dict = field(default_factory=dict)


@dataclass
class AssignFlatRequest:
    flat_id: int
    relation: str
    lives_here: bool = True
    start_date: dt.date | None = None


@dataclass
class TransferFlatRequest:
    from_flat_id: int
    flat_id: int
    date: dt.date | None = None
    confirm: bool = False


@dataclass
class LeaveFlatRequest:
    flat_id: int
    date: dt.date | None = None
    confirm: bool = False


@dataclass
class AddFamilyRequest:
    name: str
    identifier: str
    flat_id: int | None = None
    start_date: dt.date | None = None
    can_approve_visitors: bool = False
    can_pay_bills: bool = False


@dataclass
class CreateInvitationRequest:
    kind: str
    name: str
    identifier: str
    flat_id: int | None = None
    relation: str | None = None
    lives_here: bool = True
    resident_id: int | None = None
    can_approve_visitors: bool = False
    can_pay_bills: bool = False
    society_id: int | None = None
    staff_type: str | None = None


@dataclass
class SummaryRequest:
    society_id: int | None = None
    building_id: int | None = None
