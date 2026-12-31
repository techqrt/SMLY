from dataclasses import dataclass


@dataclass
class CreateDeliveryRequest:
    flat_id: int
    kind: str
    person: str
    company: str = ""
    phone: str = ""
    gate_id: int | None = None


@dataclass
class CreateVehicleRequest:
    flat_id: int
    plate: str
    vehicle_type: str
    driver: str = ""
    visit_id: int | None = None
    gate_id: int | None = None


@dataclass
class CreateResidentVehicleRequest:
    flat_id: int
    plate: str
    vehicle_type: str


@dataclass
class CreateMovementRequest:
    flat_id: int
    direction: str
    items: str
    carrier: str = ""
    plate: str = ""


@dataclass
class ReceiveRequest:
    collected_by: str = ""


@dataclass
class VehiclePhotoRequest:
    file: object
