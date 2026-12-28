from dataclasses import dataclass


@dataclass
class RegisterRequest:
    name: str
    identifier: str
    password: str


@dataclass
class IdentifierRequest:
    identifier: str


@dataclass
class LoginRequest:
    identifier: str
    password: str
    device_name: str


@dataclass
class VerifyOtpRequest:
    challenge_id: object
    code: str
    device_name: str


@dataclass
class RefreshRequest:
    refresh_token: str


@dataclass
class ResetPasswordRequest:
    challenge_id: object
    code: str
    new_password: str


@dataclass
class ChangePasswordRequest:
    current_password: str
    new_password: str
    user_id: int | None = None


@dataclass
class UpdateProfileRequest:
    name: str
    user_id: int | None = None
