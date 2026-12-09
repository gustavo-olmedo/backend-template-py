"""Sign-in identities: password hashes and SSO accounts linked to a user."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import utcnow
from app.core.security import hash_password, password_needs_rehash, verify_password
from app.models import AuthIdentity, User


async def _get(db: AsyncSession, user: User, provider: str) -> AuthIdentity | None:
    return await db.scalar(
        select(AuthIdentity).where(
            AuthIdentity.user_id == user.id, AuthIdentity.provider == provider
        )
    )


async def upsert_password(db: AsyncSession, user: User, plain: str) -> AuthIdentity:
    """Set the user's password. The caller commits."""
    identity = await _get(db, user, "password")
    if identity is None:
        identity = AuthIdentity(user_id=user.id, provider="password")
        db.add(identity)
    identity.provider_uid = user.email
    identity.password_hash = hash_password(plain)
    await db.flush()
    return identity


async def check_password_login(db: AsyncSession, user: User, plain: str) -> bool:
    """Verify a password login and record it. The caller commits.

    Rehashes the password when BCRYPT_COST was raised and keeps the
    identity's provider_uid in sync with the user's email.
    """
    identity = await _get(db, user, "password")
    if identity is None or not identity.password_hash:
        return False
    if not verify_password(plain, identity.password_hash):
        return False

    if password_needs_rehash(identity.password_hash):
        identity.password_hash = hash_password(plain)
    identity.provider_uid = user.email
    identity.last_login_at = utcnow()
    await db.flush()
    return True


async def upsert_sso(
    db: AsyncSession, user: User, provider: str, provider_uid: str
) -> AuthIdentity:
    """Link an SSO account to the user and record the login. The caller commits."""
    identity = await _get(db, user, provider)
    if identity is None:
        identity = AuthIdentity(user_id=user.id, provider=provider)
        db.add(identity)
    identity.provider_uid = provider_uid
    identity.last_login_at = utcnow()
    await db.flush()
    return identity


async def sync_password_identity_email(db: AsyncSession, user: User) -> None:
    """Keep the password identity's uid equal to the user's current email."""
    identity = await _get(db, user, "password")
    if identity is not None:
        identity.provider_uid = user.email
        await db.flush()
