from dataclasses import dataclass
from datetime import datetime


@dataclass
class CreateRoleRequest:
    code: str
    name: str
    description: str


@dataclass
class UpdateRoleRequest:
    changes: dict


@dataclass
class SetPermissionsRequest:
    codes: list
    confirm: bool
    updated_at: datetime | None
