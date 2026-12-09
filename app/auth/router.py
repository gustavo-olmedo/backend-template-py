from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import google, identities, password_tokens
from app.auth.cookies import clear_auth_cookies, set_auth_cookies
from app.auth.dependencies import CurrentUser
from app.auth.schemas import (
    ClientDevice,
    ForgotPasswordIn,
    GoogleLoginIn,
    LoginIn,
    LoginOut,
    RegisterIn,
    SetPasswordIn,
)
from app.auth.sessions import (
    TokenPair,
    create_session,
    get_active_session,
    revoke_session,
    revoke_user_sessions,
    rotate_session,
)
from app.core.config import settings
from app.core.database import DbSession
from app.core.schemas import MessageResponse, OkMessageResponse, OkResponse
from app.core.security import decode_token
from app.devices.service import upsert_by_instance
from app.mail import service as mail
from app.models import AuthIdentity, Role, User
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


@router.post("/sso/google", status_code=201, response_model=LoginOut)
async def sso_google(
    body: GoogleLoginIn, request: Request, response: Response, db: DbSession
) -> dict[str, object]:
    profile = await google.verify_id_token(body.id_token)

    # Prefer the account already linked to this Google user, then match by email.
    user = await db.scalar(
        select(User)
        .join(AuthIdentity, AuthIdentity.user_id == User.id)
        .where(
            AuthIdentity.provider == "google", AuthIdentity.provider_uid == profile.sub
        )
    ) or await db.scalar(select(User).where(User.email == profile.email))
    if user is None:
        user = User(
            first_name=profile.first_name,
            last_name=profile.last_name,
            email=profile.email,
            avatar_url=profile.picture,
            role=await get_role(db, "regular"),
        )
        db.add(user)
        await db.flush()

    await identities.upsert_sso(db, user, "google", profile.sub)
    tokens = await start_session(db, request, user, body)
    await db.commit()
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


FORGOT_PASSWORD_MESSAGE = "If that email exists, we sent a reset link."


@router.post("/forgot-password", status_code=201, response_model=OkMessageResponse)
async def forgot_password(
    body: ForgotPasswordIn, background: BackgroundTasks, db: DbSession
) -> OkMessageResponse:
    # Same answer whether or not the account exists; the mail is sent after
    # the response so timing doesn't reveal it either.
    user = await db.scalar(select(User).where(User.email == body.email))
    if user is not None:
        raw = await password_tokens.issue(db, user, "reset")
        await db.commit()
        link = password_tokens.set_password_link(raw, "reset")
        background.add_task(mail.send_reset, user.email, link)
    return OkMessageResponse(message=FORGOT_PASSWORD_MESSAGE)


@router.post("/set-password", status_code=201, response_model=OkMessageResponse)
async def set_password(body: SetPasswordIn, db: DbSession) -> OkMessageResponse:
    token = await password_tokens.verify(db, body.token, body.type)
    user = token.user
    await identities.upsert_password(db, user, body.password)
    await password_tokens.consume_all(db, user, body.type)
    if body.type == "reset":
        # A reset usually means the old password may be known to someone else.
        await revoke_user_sessions(db, user.id)
    await db.commit()
    return OkMessageResponse(message="Password updated")
