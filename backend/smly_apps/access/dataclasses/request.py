from dataclasses import dataclass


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
