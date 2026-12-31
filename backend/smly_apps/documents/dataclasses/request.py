from dataclasses import dataclass


@dataclass
class CreateCategoryRequest:
    society_id: int
    name: str


@dataclass
class UploadDocumentRequest:
    society_id: int
    category_id: int
    title: str
    description: str
    wing_ids: list
    admins_only: bool
    notify: bool
    replaces_id: int | None
    file: object
