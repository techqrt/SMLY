from dataclasses import dataclass
from datetime import date, datetime


@dataclass
class CreatePostRequest:
    society_id: int
    title: str
    body: str
    wing_ids: list
    notify: bool


@dataclass
class CreateAnnouncementRequest(CreatePostRequest):
    pinned: bool
    shows_until: date | None


@dataclass
class CreateEventRequest(CreatePostRequest):
    starts_at: datetime
    ends_at: datetime
    place: str


@dataclass
class ReplyRequest:
    flat_id: int
    coming: bool
    people: int


@dataclass
class FileRequest:
    file: object
