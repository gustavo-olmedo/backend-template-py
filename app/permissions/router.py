from collections.abc import Sequence

from fastapi import APIRouter
from sqlalchemy import select

from app.auth.dependencies import CurrentUser
from app.core.database import DbSession
from app.models import Permission
from app.roles.schemas import PermissionOut

router = APIRouter(prefix="/permissions", tags=["permissions"])


@router.get("", response_model=list[PermissionOut])
async def list_permissions(_user: CurrentUser, db: DbSession) -> Sequence[Permission]:
    return (await db.scalars(select(Permission).order_by(Permission.name))).all()
