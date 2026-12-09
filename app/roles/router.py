import uuid
from collections.abc import Sequence

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.dependencies import require_permission
from app.core.database import DbSession
from app.models import Permission, Role
from app.roles.schemas import (
    RoleDetailOut,
    RoleIn,
    RoleUpdateIn,
    RoleWithPermissionsOut,
)

router = APIRouter(
    prefix="/roles", tags=["roles"], dependencies=[require_permission("roles")]
)


async def _permissions(db: AsyncSession, ids: list[uuid.UUID]) -> list[Permission]:
    found = (await db.scalars(select(Permission).where(Permission.id.in_(ids)))).all()
    if len(found) != len(set(ids)):
        raise HTTPException(status_code=400, detail="Unknown permission ids")
    return list(found)


async def _get_role(db: AsyncSession, role_id: uuid.UUID) -> Role:
    role = await db.get(Role, role_id)
    if role is None:
        raise HTTPException(status_code=404, detail="Role not found")
    return role


@router.get("", response_model=list[RoleWithPermissionsOut])
async def list_roles(db: DbSession) -> Sequence[Role]:
    query = select(Role).where(Role.is_active.is_(True)).order_by(Role.name)
    return (await db.scalars(query)).all()


@router.post("", status_code=201, response_model=RoleDetailOut)
async def create_role(body: RoleIn, db: DbSession) -> Role:
    role = Role(name=body.name, permissions=await _permissions(db, body.permission_ids))
    db.add(role)
    await db.commit()
    return role


@router.get("/{role_id}", response_model=RoleDetailOut)
async def get_role(role_id: uuid.UUID, db: DbSession) -> Role:
    return await _get_role(db, role_id)


@router.put("/{role_id}", response_model=RoleDetailOut)
async def update_role(role_id: uuid.UUID, body: RoleUpdateIn, db: DbSession) -> Role:
    role = await _get_role(db, role_id)
    if role.is_system and body.name != role.name:
        # Seeders and sign-up look system roles up by name.
        raise HTTPException(status_code=400, detail="System roles cannot be renamed")
    role.name = body.name
    if body.permission_ids is not None:
        role.permissions = await _permissions(db, body.permission_ids)
    await db.commit()
    return role


@router.delete("/{role_id}", response_model=RoleDetailOut)
async def delete_role(role_id: uuid.UUID, db: DbSession) -> Role:
    """Deactivate a role. System roles are returned unchanged."""
    role = await _get_role(db, role_id)
    if not role.is_system:
        role.is_active = False
        await db.commit()
    return role
