from dataclasses import dataclass


@dataclass
class CreateUnitRequest:
    fields: dict


@dataclass
class ImportRequest:
    society_id: int
    file: object
    dry_run: bool
