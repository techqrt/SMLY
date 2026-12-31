import datetime as dt
from dataclasses import dataclass


@dataclass
class ReportQuery:
    society_id: int | None = None
    building_id: int | None = None
    from_date: dt.date | None = None
    to_date: dt.date | None = None
    group_by: str = "month"
    report: str = ""
    page_num: int = 1
    limit: int = 10
    present_url: str = ""
