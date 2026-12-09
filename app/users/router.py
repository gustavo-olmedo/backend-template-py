import logging
import math
import uuid
from typing import Annotated

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    File,
    HTTPException,
    Query,
    UploadFile,
)
from fastapi.concurrency import run_in_threadpool
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import identities, password_tokens
from app.auth.dependencies import CurrentUser, get_token_payload, require_permission
from app.auth.sessions import revoke_user_sessions
from app.core.database import DbSession
from app.core.rate_limit import RateLimiter
from app.core.schemas import OkResponse
from app.core.security import TokenPayload
from app.mail import service as mail
from app.models import Role, User
from app.storage import get_storage
from app.users.avatar import ALLOWED_CONTENT_TYPES, MAX_BYTES, normalize_avatar
from app.users.schemas import (
    PageMeta,
    PasswordChangeIn,
    ProfileIn,
    UserIn,
    UserOut,
    UserPage,
)

router = APIRouter(prefix="/users", tags=["users"])
can_manage_users = [require_permission("users")]

logger = logging.getLogger(__name__)

PAGE_SIZE = 7
avatar_limiter = RateLimiter(limit=5, window_seconds=60)


async def _get_user(db: AsyncSession, user_id: uuid.UUID) -> User:
    user = await db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


async def _active_role(db: AsyncSession, role_id: uuid.UUID) -> Role:
    role = await db.get(Role, role_id)
    if role is None or not role.is_active:
        raise HTTPException(status_code=400, detail="Role not found")
    return role


async def _flush_unique_email(db: AsyncSession) -> None:
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="Email already in use") from None


@router.get("", response_model=UserPage, dependencies=can_manage_users)
async def list_users(
    db: DbSession,
    page: Annotated[int, Query(ge=1)] = 1,
    search: Annotated[str | None, Query(max_length=255)] = None,
) -> UserPage:
    query = select(User)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        query = query.where(
            or_(
                User.first_name.ilike(pattern),
                User.last_name.ilike(pattern),
                User.email.ilike(pattern),
                func.concat(User.first_name, " ", User.last_name).ilike(pattern),
            )
        )
    total = await db.scalar(select(func.count()).select_from(query.subquery())) or 0
    users = await db.scalars(
        query.order_by(User.created_at, User.email)
        .limit(PAGE_SIZE)
        .offset((page - 1) * PAGE_SIZE)
    )
    return UserPage(
        data=[UserOut.model_validate(user) for user in users],
        meta=PageMeta(total=total, page=page, last_page=math.ceil(total / PAGE_SIZE)),
    )


@router.post("", status_code=201, response_model=UserOut, dependencies=can_manage_users)
async def create_user(body: UserIn, background: BackgroundTasks, db: DbSession) -> User:
    """Create a user and email them a link to choose their password."""
    user = User(
        first_name=body.first_name,
        last_name=body.last_name,
        email=body.email,
        role=await _active_role(db, body.role_id),
    )
    db.add(user)
    await _flush_unique_email(db)
    raw = await password_tokens.issue(db, user, "invite")
    await db.commit()
    link = password_tokens.set_password_link(raw, "invite")
    background.add_task(mail.send_invite, user.email, link)
    return user


@router.patch("/me/info", response_model=UserOut)
async def update_my_info(body: ProfileIn, user: CurrentUser, db: DbSession) -> User:
    user.first_name = body.first_name
    user.last_name = body.last_name
    user.email = body.email
    await _flush_unique_email(db)
    await identities.sync_password_identity_email(db, user)
    await db.commit()
    return user


@router.patch("/me/password", response_model=UserOut)
async def update_my_password(
    body: PasswordChangeIn,
    user: CurrentUser,
    payload: Annotated[TokenPayload, Depends(get_token_payload)],
    db: DbSession,
) -> User:
    await identities.upsert_password(db, user, body.password)
    # Sign out other sessions; keep the one making this request.
    await revoke_user_sessions(db, user.id, except_session=payload.sid)
    await db.commit()
    return user


@router.patch("/me/avatar", response_model=UserOut)
async def update_my_avatar(
    user: CurrentUser, db: DbSession, avatar: UploadFile = File(...)
) -> User:
    """Upload a JPEG, PNG, GIF or WEBP (max 5MB), stored as a 512x512 WEBP."""
    avatar_limiter.hit(str(user.id))
    if avatar.content_type not in ALLOWED_CONTENT_TYPES:
        raise HTTPException(
            status_code=400, detail="Only JPEG, PNG, GIF, WEBP are allowed"
        )
    data = await avatar.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=400, detail="File too large (max 5MB).")

    normalized = await run_in_threadpool(normalize_avatar, data)
    storage = get_storage()
    uploaded = await storage.upload(normalized, extension="webp")

    previous = user.avatar_public_id
    user.avatar_url = uploaded.url
    user.avatar_public_id = uploaded.public_id
    await db.commit()

    if previous:
        try:
            await storage.delete(previous)
        except Exception:  # Best effort: a leftover file is harmless.
            logger.warning("Could not delete old avatar %s", previous, exc_info=True)
    return user


@router.get("/{user_id}", response_model=UserOut, dependencies=can_manage_users)
async def get_user(user_id: uuid.UUID, db: DbSession) -> User:
    return await _get_user(db, user_id)


@router.put("/{user_id}", response_model=UserOut, dependencies=can_manage_users)
async def update_user(user_id: uuid.UUID, body: UserIn, db: DbSession) -> User:
    user = await _get_user(db, user_id)
    user.first_name = body.first_name
    user.last_name = body.last_name
    user.email = body.email
    if body.role_id != user.role_id:
        user.role = await _active_role(db, body.role_id)
    await _flush_unique_email(db)
    await identities.sync_password_identity_email(db, user)
    await db.commit()
    return user


@router.delete("/{user_id}", response_model=OkResponse, dependencies=can_manage_users)
async def delete_user(
    user_id: uuid.UUID, current: CurrentUser, db: DbSession
) -> OkResponse:
    if user_id == current.id:
        raise HTTPException(status_code=400, detail="You cannot delete yourself")
    await db.delete(await _get_user(db, user_id))
    await db.commit()
    return OkResponse()
