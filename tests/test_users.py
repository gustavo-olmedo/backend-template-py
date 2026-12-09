import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.commands.seed_permissions_roles import ensure_user
from app.mail import service as mail
from app.models import AuthIdentity, Role, User
from tests.conftest import ADMIN_EMAIL, PASSWORD, REGULAR_EMAIL, login


@pytest.fixture(autouse=True)
def clear_outbox() -> None:
    mail.outbox.clear()


async def role_id(db: AsyncSession, name: str) -> str:
    return str(await db.scalar(select(Role.id).where(Role.name == name)))


async def test_list_users_is_paginated_and_searchable(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    regular = await db.scalar(select(Role).where(Role.name == "regular"))
    for i in range(8):
        await ensure_user(
            db,
            email=f"demo{i}@mail.com",
            first_name=f"Demo{i}",
            last_name="Person",
            role=regular,
            password=PASSWORD,
        )
    await db.commit()

    first = (await admin_client.get("/api/users")).json()
    second = (await admin_client.get("/api/users", params={"page": 2})).json()

    assert first["meta"] == {"total": 10, "page": 1, "lastPage": 2}
    assert len(first["data"]) == 7 and len(second["data"]) == 3
    assert set(first["data"][0]) == {
        "id",
        "firstName",
        "lastName",
        "email",
        "avatarUrl",
        "avatarPublicId",
        "role",
    }
    found = (
        await admin_client.get("/api/users", params={"search": "demo3 PERSON"})
    ).json()
    assert [u["email"] for u in found["data"]] == ["demo3@mail.com"]


async def test_regular_users_can_view_but_not_edit_users(
    regular_client: AsyncClient, db: AsyncSession
) -> None:
    assert (await regular_client.get("/api/users")).status_code == 200

    response = await regular_client.post(
        "/api/users",
        json={
            "firstName": "New",
            "lastName": "User",
            "email": "new@mail.com",
            "roleId": await role_id(db, "regular"),
        },
    )
    assert response.status_code == 403
    assert response.json()["message"] == "Forbidden resource"


async def test_create_user_sends_an_invitation(
    admin_client: AsyncClient, db: AsyncSession, client: AsyncClient
) -> None:
    response = await admin_client.post(
        "/api/users",
        json={
            "firstName": "John",
            "lastName": "Smith",
            "email": "John@Mail.com",
            "roleId": await role_id(db, "regular"),
        },
    )

    assert response.status_code == 201, response.text
    assert response.json()["email"] == "john@mail.com"
    assert [m.subject for m in mail.outbox] == ["Set up your password"]
    assert "type=invite" in mail.outbox[0].text

    duplicate = await admin_client.post(
        "/api/users",
        json={
            "firstName": "John",
            "lastName": "Again",
            "email": "john@mail.com",
            "roleId": await role_id(db, "regular"),
        },
    )
    assert duplicate.status_code == 409


async def test_get_update_and_delete_a_user(
    admin_client: AsyncClient, db: AsyncSession
) -> None:
    regular = await db.scalar(select(User).where(User.email == REGULAR_EMAIL))
    url = f"/api/users/{regular.id}"

    assert (await admin_client.get(url)).json()["email"] == REGULAR_EMAIL
    assert (await admin_client.get(f"/api/users/{uuid.uuid4()}")).status_code == 404
    assert (await admin_client.get("/api/users/not-a-uuid")).status_code == 400

    updated = await admin_client.put(
        url,
        json={
            "firstName": "Reg",
            "lastName": "Ular",
            "email": "reg@mail.com",
            "roleId": await role_id(db, "admin"),
        },
    )
    assert updated.status_code == 200
    assert updated.json()["role"]["name"] == "admin"
    # The password login follows the new email.
    identity = await db.scalar(
        select(AuthIdentity).where(AuthIdentity.user_id == regular.id)
    )
    await db.refresh(identity)
    assert identity.provider_uid == "reg@mail.com"

    taken = await admin_client.put(
        url,
        json={
            "firstName": "Reg",
            "lastName": "Ular",
            "email": ADMIN_EMAIL,
            "roleId": await role_id(db, "admin"),
        },
    )
    assert taken.status_code == 409

    assert (await admin_client.delete(url)).json() == {"ok": True}
    assert (await admin_client.get(url)).status_code == 404


async def test_admins_cannot_delete_themselves(admin_client: AsyncClient) -> None:
    me = (await admin_client.get("/api/user")).json()

    response = await admin_client.delete(f"/api/users/{me['id']}")

    assert response.status_code == 400


async def test_update_my_profile_and_password(client: AsyncClient) -> None:
    # Sign in on another device first, then on this one.
    await login(client, REGULAR_EMAIL)
    other_refresh = client.cookies.get("refresh_token")
    await login(client, REGULAR_EMAIL)

    info = await client.patch(
        "/api/users/me/info",
        json={"firstName": "Rita", "lastName": "Regular", "email": "rita@mail.com"},
    )
    assert info.status_code == 200
    assert info.json()["firstName"] == "Rita"

    password = await client.patch(
        "/api/users/me/password",
        json={"password": "AnotherPass1!", "passwordConfirm": "AnotherPass1!"},
    )
    assert password.status_code == 200
    # This session stays signed in; the other one was revoked.
    assert (await client.get("/api/user")).status_code == 200
    client.cookies.set("refresh_token", other_refresh)
    assert (await client.post("/api/token/refresh")).status_code == 401
    await login(client, "rita@mail.com", "AnotherPass1!")

    mismatch = await client.patch(
        "/api/users/me/password",
        json={"password": "AnotherPass1!", "passwordConfirm": "nope"},
    )
    assert mismatch.status_code == 400
