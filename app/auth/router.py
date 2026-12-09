from fastapi import APIRouter, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import identities
from app.auth.cookies import clear_auth_cookies, set_auth_cookies
from app.auth.dependencies import CurrentUser
from app.auth.schemas import ClientDevice, LoginIn, LoginOut, RegisterIn
from app.auth.sessions import (
    TokenPair,
    create_session,
    get_active_session,
    revoke_session,
    rotate_session,
)
from app.core.config import settings
from app.core.database import DbSession
from app.core.schemas import MessageResponse, OkResponse
from app.core.security import decode_token
from app.devices.service import upsert_by_instance
from app.models import Role, User
from app.users.schemas import CurrentUserOut, UserOut

router = APIRouter(tags=["auth"])


async def get_role(db: AsyncSession, name: str) -> Role:
    role = await db.scalar(select(Role).where(Role.name == name))
    if role is None:
        raise HTTPException(
            status_code=500, detail=f"Role '{name}' missing. Run the seeders."
        )
    return role


async def start_session(
    db: AsyncSession, request: Request, user: User, client: ClientDevice
) -> TokenPair:
    """Register the client's device (if any) and open a session for it."""
    device = None
    if client.app_instance_id is not None:
        device = await upsert_by_instance(
            db, user, client.app_instance_id, client.platform, client.device_info()
        )
    return await create_session(
        db,
        user,
        device=device,
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
    )


@router.post("/register", status_code=201, response_model=UserOut)
async def register(body: RegisterIn, db: DbSession) -> User:
    user = User(
        first_name=body.first_name,
        last_name=body.last_name,
        email=body.email,
        role=await get_role(db, "regular"),
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        raise HTTPException(status_code=409, detail="Email already in use") from None
    await identities.upsert_password(db, user, body.password)
    await db.commit()
    return user


@router.post("/login", status_code=201, response_model=LoginOut)
async def login(
    body: LoginIn, request: Request, response: Response, db: DbSession
) -> dict[str, object]:
    user = await db.scalar(select(User).where(User.email == body.email))
    if user is None or not await identities.check_password_login(
        db, user, body.password
    ):
        raise HTTPException(status_code=400, detail="Invalid credentials")

    tokens = await start_session(db, request, user, body)
    await db.commit()
    # Cookies are only set once the session is stored.
    set_auth_cookies(response, tokens.access, tokens.refresh)
    return {"user": user, "access_token": tokens.access}


@router.post("/token/refresh", status_code=201, response_model=OkResponse)
async def refresh(request: Request, response: Response, db: DbSession) -> OkResponse:
    presented = request.cookies.get(settings.auth_refresh_cookie_name)
    if not presented:
        raise HTTPException(status_code=401, detail="Missing refresh token")

    payload = decode_token(presented, settings.auth_refresh_cookie_name)
    session = (
        await get_active_session(db, payload.sid, payload.sub) if payload else None
    )
    tokens = await rotate_session(db, session, presented) if session else None
    if tokens is None:
        raise HTTPException(status_code=401, detail="Session invalid")

    await db.commit()
    set_auth_cookies(response, tokens.access, tokens.refresh)
    return OkResponse()


@router.post("/logout", status_code=201, response_model=MessageResponse)
async def logout(
    request: Request, response: Response, db: DbSession
) -> MessageResponse:
    presented = request.cookies.get(settings.auth_refresh_cookie_name)
    payload = (
        decode_token(presented, settings.auth_refresh_cookie_name)
        if presented
        else None
    )
    if payload is not None:
        await revoke_session(db, payload.sid)
        await db.commit()
    clear_auth_cookies(response)
    return MessageResponse(message="Success")


@router.get("/user", response_model=CurrentUserOut)
async def me(user: CurrentUser) -> User:
    return user
