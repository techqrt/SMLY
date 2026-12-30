import datetime as dt
from dataclasses import dataclass


@dataclass
class LogQuery:
    page_num: int = 1
    limit: int = 10
    from_date: dt.date | None = None
    to_date: dt.date | None = None
    society_id: int | None = None
    action: str = ""
    present_url: str = ""


@dataclass
class AuditQuery(LogQuery):
    actor_id: int | None = None
    record_type: str = ""
    record_id: str = ""


@dataclass
class ActivityQuery(LogQuery):
    # Not `user_id`: the validation layer overwrites that name with the caller.
    person_id: int | None = None
