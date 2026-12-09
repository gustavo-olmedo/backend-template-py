"""Single-use links for invitations and password resets."""

from datetime import timedelta
from urllib.parse import urlencode

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import utcnow
from app.core.security import random_token, sha256_hex
from app.models import PasswordToken, User
from app.models.auth import PasswordTokenType

DEFAULT_TTL = timedelta(hours=48)


async def issue(
    db: AsyncSession, user: User, type: PasswordTokenType, ttl: timedelta = DEFAULT_TTL
) -> str:
    """Store a hashed token and return the raw one. The caller commits."""
    raw = random_token()
    db.add(
        PasswordToken(
            user_id=user.id,
            token_hash=sha256_hex(raw),
            type=type,
            expires_at=utcnow() + ttl,
        )
    )
    await db.flush()
    return raw


def set_password_link(raw: str, type: PasswordTokenType) -> str:
    query = urlencode({"token": raw, "type": type})
    return f"{settings.public_fe_app_url}/set-password?{query}"


async def verify(db: AsyncSession, raw: str, type: PasswordTokenType) -> PasswordToken:
    token = await db.scalar(
        select(PasswordToken).where(
            PasswordToken.token_hash == sha256_hex(raw), PasswordToken.type == type
        )
    )
    if token is None:
        raise HTTPException(status_code=400, detail="Invalid or already used link.")
    if token.consumed_at is not None:
        raise HTTPException(status_code=400, detail="This link was already used.")
    if token.expires_at <= utcnow():
        raise HTTPException(status_code=400, detail="Link expired.")
    return token


async def consume_all(db: AsyncSession, user: User, type: PasswordTokenType) -> None:
    """Invalidate every pending link of this type for the user."""
    await db.execute(
        update(PasswordToken)
        .where(
            PasswordToken.user_id == user.id,
            PasswordToken.type == type,
            PasswordToken.consumed_at.is_(None),
        )
        .values(consumed_at=utcnow())
    )
