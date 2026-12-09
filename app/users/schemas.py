import uuid

from pydantic import model_validator

from app.core.schemas import CamelModel
from app.core.validators import Email, NonEmptyStr, Password
from app.roles.schemas import RoleOut, RoleWithPermissionsOut


class UserOut(CamelModel):
    id: uuid.UUID
    first_name: str
    last_name: str
    email: str
    avatar_url: str | None = None
    avatar_public_id: str | None = None
    role: RoleOut


class CurrentUserOut(UserOut):
    """The signed-in user, with the permissions the frontend uses for UX."""

    role: RoleWithPermissionsOut


class UserIn(CamelModel):
    first_name: NonEmptyStr
    last_name: NonEmptyStr
    email: Email
    role_id: uuid.UUID


class ProfileIn(CamelModel):
    first_name: NonEmptyStr
    last_name: NonEmptyStr
    email: Email


class PasswordChangeIn(CamelModel):
    password: Password
    password_confirm: str

    @model_validator(mode="after")
    def _passwords_match(self) -> "PasswordChangeIn":
        if self.password != self.password_confirm:
            raise ValueError("Passwords do not match")
        return self


class PageMeta(CamelModel):
    total: int
    page: int
    last_page: int


class UserPage(CamelModel):
    data: list[UserOut]
    meta: PageMeta
