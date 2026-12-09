import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import bcrypt
import jwt

from app.core.config import settings

# bcrypt only looks at the first 72 bytes; longer passwords are rejected by
# validation instead of being silently truncated.
BCRYPT_MAX_BYTES = 72


def hash_password(plain: str) -> str:
    salt = bcrypt.gensalt(rounds=settings.bcrypt_cost)
    return bcrypt.hashpw(plain.encode(), salt).decode()


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode(), hashed.encode())
    except ValueError:
        return False


def password_needs_rehash(hashed: str) -> bool:
    """True when the stored hash uses fewer rounds than BCRYPT_COST."""
    try:
        rounds = int(hashed.split("$")[2])
    except (IndexError, ValueError):
        return True
    return rounds < settings.bcrypt_cost


def sha256_hex(value: str) -> str:
    """Hash for high-entropy secrets (refresh tokens, password links)."""
    return hashlib.sha256(value.encode()).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def random_token() -> str:
    return secrets.token_hex(32)


@dataclass(frozen=True)
class TokenPayload:
    sub: uuid.UUID
    sid: uuid.UUID
    typ: str


def _encode(user_id: uuid.UUID, session_id: uuid.UUID, typ: str, ttl: timedelta) -> str:
    now = datetime.now(UTC)
    claims = {
        "sub": str(user_id),
        "sid": str(session_id),
        "typ": typ,
        "iat": now,
        "exp": now + ttl,
        # Unique id so two tokens issued in the same second still differ.
        "jti": secrets.token_hex(8),
    }
    return jwt.encode(claims, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def create_access_token(user_id: uuid.UUID, session_id: uuid.UUID) -> str:
    return _encode(
        user_id,
        session_id,
        settings.auth_cookie_name,
        timedelta(minutes=settings.access_token_ttl_minutes),
    )


def create_refresh_token(user_id: uuid.UUID, session_id: uuid.UUID) -> str:
    return _encode(
        user_id,
        session_id,
        settings.auth_refresh_cookie_name,
        timedelta(days=settings.refresh_token_ttl_days),
    )


def decode_token(token: str, expected_typ: str) -> TokenPayload | None:
    """Return the payload of a valid token of the given type, else None."""
    try:
        claims = jwt.decode(
            token,
            settings.jwt_secret,
            algorithms=[settings.jwt_algorithm],
            options={"require": ["sub", "sid", "typ", "exp"]},
        )
        if claims["typ"] != expected_typ:
            return None
        return TokenPayload(
            sub=uuid.UUID(claims["sub"]),
            sid=uuid.UUID(claims["sid"]),
            typ=claims["typ"],
        )
    except (jwt.PyJWTError, ValueError, KeyError):
        return None
