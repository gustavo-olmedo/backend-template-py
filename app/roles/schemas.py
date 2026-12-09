import uuid

from pydantic import Field

from app.core.schemas import CamelModel
from app.core.validators import NonEmptyStr


class PermissionOut(CamelModel):
    id: uuid.UUID
    name: str


class RoleOut(CamelModel):
    id: uuid.UUID
    name: str


class RoleWithPermissionsOut(RoleOut):
    permissions: list[PermissionOut]


class RoleDetailOut(RoleWithPermissionsOut):
    is_active: bool
    is_system: bool


class RoleIn(CamelModel):
    name: NonEmptyStr
    permission_ids: list[uuid.UUID] = Field(min_length=1)


class RoleUpdateIn(CamelModel):
    name: NonEmptyStr
    permission_ids: list[uuid.UUID] | None = Field(default=None, min_length=1)
