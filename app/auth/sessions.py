"""Server-side sessions backing the access/refresh token pair."""

import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import utcnow
from app.core.security import (
    constant_time_equals,
    create_access_token,
    create_refresh_token,
    sha256_hex,
)
from app.models import Device, Session, User


@dataclass(frozen=True)
class TokenPair:
    access: str
    refresh: str


def _expiry():
    return utcnow() + timedelta(days=settings.refresh_token_ttl_days)


async def create_session(
    db: AsyncSession,
    user: User,
    *,
    device: Device | None = None,
    ip: str | None = None,
    user_agent: str | None = None,
) -> TokenPair:
    """Insert a session and return its tokens. The caller commits."""
    session_id = uuid.uuid4()
    tokens = TokenPair(
        access=create_access_token(user.id, session_id),
        refresh=create_refresh_token(user.id, session_id),
    )
    db.add(
        Session(
            id=session_id,
            user_id=user.id,
            device_id=device.id if device else None,
            refresh_token_hash=sha256_hex(tokens.refresh),
            ip=ip,
            user_agent=user_agent,
            expires_at=_expiry(),
        )
    )
    await db.flush()
    return tokens


async def get_active_session(
    db: AsyncSession, session_id: uuid.UUID, user_id: uuid.UUID
) -> Session | None:
    return await db.scalar(
        select(Session).where(
            Session.id == session_id,
            Session.user_id == user_id,
            Session.revoked_at.is_(None),
            Session.expires_at > utcnow(),
        )
    )


async def rotate_session(
    db: AsyncSession, session: Session, presented_refresh: str
) -> TokenPair | None:
    """Swap the refresh token if `presented_refresh` is the current one."""
    if not constant_time_equals(
        sha256_hex(presented_refresh), session.refresh_token_hash
    ):
        return None
    tokens = TokenPair(
        access=create_access_token(session.user_id, session.id),
        refresh=create_refresh_token(session.user_id, session.id),
    )
    session.refresh_token_hash = sha256_hex(tokens.refresh)
    session.expires_at = _expiry()
    await db.flush()
    return tokens


async def revoke_session(db: AsyncSession, session_id: uuid.UUID) -> None:
    await db.execute(
        update(Session)
        .where(Session.id == session_id, Session.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )


async def revoke_user_sessions(
    db: AsyncSession, user_id: uuid.UUID, *, except_session: uuid.UUID | None = None
) -> None:
    query = update(Session).where(
        Session.user_id == user_id, Session.revoked_at.is_(None)
    )
    if except_session is not None:
        query = query.where(Session.id != except_session)
    await db.execute(query.values(revoked_at=utcnow()))


async def revoke_device_sessions(db: AsyncSession, device_id: uuid.UUID) -> None:
    await db.execute(
        update(Session)
        .where(Session.device_id == device_id, Session.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
