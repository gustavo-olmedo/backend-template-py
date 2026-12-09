from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy import select

from app.auth.sessions import get_active_session
from app.core.config import settings
from app.core.database import DbSession
from app.core.security import TokenPayload, decode_token
from app.models import User


def _access_token(request: Request) -> str | None:
    token = request.cookies.get(settings.auth_cookie_name)
    if token:
        return token
    header = request.headers.get("authorization", "")
    if header.lower().startswith("bearer "):
        return header[7:].strip() or None
    return None


async def get_token_payload(request: Request, db: DbSession) -> TokenPayload:
    """Validate the access token (cookie or Bearer) and its session.

    Checking the session makes logout and revocation take effect at once
    instead of when the access token expires.
    """
    token = _access_token(request)
    payload = decode_token(token, settings.auth_cookie_name) if token else None
    if payload is None or not await get_active_session(db, payload.sid, payload.sub):
        raise HTTPException(status_code=401, detail="Unauthorized")
    return payload


async def get_current_user(
    payload: Annotated[TokenPayload, Depends(get_token_payload)], db: DbSession
) -> User:
    user = await db.scalar(select(User).where(User.id == payload.sub))
    if user is None:
        raise HTTPException(status_code=401, detail="Unauthorized")
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_permission(resource: str):
    """Allow reads with view_<resource> or edit_<resource>; writes need edit_."""

    async def checker(request: Request, user: CurrentUser) -> User:
        names = {p.name for p in user.role.permissions}
        allowed = (
            {f"view_{resource}", f"edit_{resource}"}
            if request.method == "GET"
            else {f"edit_{resource}"}
        )
        if not user.role.is_active or names.isdisjoint(allowed):
            raise HTTPException(status_code=403, detail="Forbidden resource")
        return user

    return Depends(checker)
