import uuid

from app.core.schemas import CamelModel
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
