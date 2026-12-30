from dataclasses import dataclass


@dataclass
class CreateCategoryRequest:
    society_id: int
    name: str


@dataclass
class CreateComplaintRequest:
    society_id: int
    category_id: int
    title: str
    description: str
    flat_id: int | None = None
    place: str = ""
    priority: str = "normal"


@dataclass
class AssignRequest:
    admin_id: int | None = None  # not `user_id`: that is always the caller
    staff_id: int | None = None
    provider_id: int | None = None
    note: str = ""


@dataclass
class NoteRequest:
    note: str = ""


@dataclass
class FeedbackRequest:
    rating: int
    comment: str = ""


@dataclass
class FileRequest:
    file: object
