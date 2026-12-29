from dataclasses import dataclass


@dataclass
class CreateUserRequest:
    name: str
    identifier: str
