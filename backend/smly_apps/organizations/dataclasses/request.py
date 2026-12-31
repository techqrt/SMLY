from dataclasses import dataclass


@dataclass
class ChangesRequest:
    """Only the fields the client actually sent."""

    changes: dict


@dataclass
class CreateSocietyRequest:
    fields: dict


@dataclass
class CreateAdminRequest:
    society_id: int
    name: str
    identifier: str
    role_id: int | None = None


@dataclass
class AdminStatusRequest:
    is_active: bool
    confirm: bool = False


@dataclass
class ConfirmRequest:
    confirm: bool = False
