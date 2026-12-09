"""Seed 10 demo users with the regular role.

Usage: python -m app.commands.seed_users
Requires the regular role (run seed_permissions_roles first).
"""

import asyncio
import sys

from sqlalchemy import select

from app.commands.seed_permissions_roles import ensure_user
from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.models import Role


async def main() -> None:
    async with SessionLocal() as db:
        regular = await db.scalar(select(Role).where(Role.name == "regular"))
        if regular is None:
            raise RuntimeError(
                "Regular role not found. Run seed_permissions_roles first."
            )
        for i in range(1, 11):
            await ensure_user(
                db,
                email=f"user{i}@mail.com",
                first_name=f"User{i}",
                last_name="Demo",
                role=regular,
                password=settings.demo_user_password,
            )
        await db.commit()
    await engine.dispose()
    print("Seeded 10 regular users (with password identities).")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except Exception as exc:
        print(f"Users seed failed: {exc}", file=sys.stderr)
        sys.exit(1)
