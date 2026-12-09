"""Seed permissions, the admin/regular roles and the default admin user.

Usage: python -m app.commands.seed_permissions_roles
Idempotent: safe to run repeatedly.
"""

import asyncio
import sys

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.identities import upsert_password
from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.models import Permission, Role, User

PERMISSIONS = ["view_users", "edit_users", "view_roles", "edit_roles"]
ROLES: dict[str, list[str]] = {
    "admin": PERMISSIONS,
    "regular": ["view_users", "view_roles"],
}


async def seed_permissions_and_roles(db: AsyncSession) -> dict[str, Role]:
    by_name: dict[str, Permission] = {
        p.name: p for p in await db.scalars(select(Permission))
    }
    for name in PERMISSIONS:
        if name not in by_name:
            by_name[name] = Permission(name=name)
            db.add(by_name[name])
    await db.flush()

    roles: dict[str, Role] = {}
    for role_name, permission_names in ROLES.items():
        role = await db.scalar(select(Role).where(Role.name == role_name))
        if role is None:
            role = Role(name=role_name)
            db.add(role)
        role.is_system = True
        role.is_active = True
        role.permissions = [by_name[n] for n in permission_names]
        roles[role_name] = role
    await db.flush()
    return roles


async def ensure_user(
    db: AsyncSession,
    *,
    email: str,
    first_name: str,
    last_name: str,
    role: Role,
    password: str,
) -> User:
    user = await db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, first_name=first_name, last_name=last_name, role=role)
        db.add(user)
    else:
        user.role = role
    await db.flush()
    await upsert_password(db, user, password)
    return user


async def main() -> None:
    async with SessionLocal() as db:
        roles = await seed_permissions_and_roles(db)
        await ensure_user(
            db,
            email=settings.default_admin_email.lower(),
            first_name="admin",
            last_name="admin",
            role=roles["admin"],
            password=settings.default_admin_password,
        )
        await db.commit()
    await engine.dispose()
    print("Permissions & roles seeded; admin user ensured.")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:
        print(f"Seed failed: {exc}", file=sys.stderr)
        sys.exit(1)
