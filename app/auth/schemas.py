import uuid
from typing import Literal

from pydantic import model_validator

from app.core.schemas import CamelModel
from app.core.validators import Email, NonEmptyStr, Password
from app.devices.schemas import DeviceInfo, Platform
from app.users.schemas import UserOut


class RegisterIn(CamelModel):
    first_name: NonEmptyStr
    last_name: NonEmptyStr
    email: Email
    password: Password
    password_confirm: str

    @model_validator(mode="after")
    def _passwords_match(self) -> "RegisterIn":
        if self.password != self.password_confirm:
            raise ValueError("Passwords do not match")
        return self


class ClientDevice(DeviceInfo):
    """Optional device details a client can attach to a sign-in."""

    app_instance_id: uuid.UUID | None = None
    platform: Platform = "web"

    def device_info(self) -> DeviceInfo:
        return DeviceInfo.model_validate(
            self.model_dump(include=set(DeviceInfo.model_fields), exclude_unset=True)
        )


class LoginIn(ClientDevice):
    email: Email
    password: str


class GoogleLoginIn(ClientDevice):
    id_token: NonEmptyStr


class LoginOut(CamelModel):
    user: UserOut
    access_token: str


class ForgotPasswordIn(CamelModel):
    email: Email


class SetPasswordIn(CamelModel):
    token: NonEmptyStr
    type: Literal["invite", "reset"]
    password: Password
    password_confirm: str

    @model_validator(mode="after")
    def _passwords_match(self) -> "SetPasswordIn":
        if self.password != self.password_confirm:
            raise ValueError("Passwords do not match")
        return self
