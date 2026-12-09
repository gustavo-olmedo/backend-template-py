import uuid

from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import create_access_token
from app.models import Device, Session
from tests.conftest import ADMIN_EMAIL, PASSWORD, login


async def test_register_creates_a_regular_user(client: AsyncClient) -> None:
    response = await client.post(
        "/api/register",
        json={
            "firstName": "Alice",
            "lastName": "Doe",
            "email": "Alice@Mail.com",
            "password": "Password123!",
            "passwordConfirm": "Password123!",
        },
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["email"] == "alice@mail.com"
    assert body["firstName"] == "Alice"
    assert body["role"]["name"] == "regular"
    assert "permissions" not in body["role"]
    await login(client, "alice@mail.com", "Password123!")


async def test_register_rejects_duplicates_and_mismatched_passwords(
    client: AsyncClient,
) -> None:
    payload = {
        "firstName": "Ada",
        "lastName": "Admin",
        "email": ADMIN_EMAIL,
        "password": "Password123!",
        "passwordConfirm": "Password123!",
    }
    duplicate = await client.post("/api/register", json=payload)
    assert duplicate.status_code == 409

    mismatch = await client.post(
        "/api/register",
        json={**payload, "email": "new@mail.com", "passwordConfirm": "Different1!"},
    )
    assert mismatch.status_code == 400
    assert mismatch.json()["statusCode"] == 400
    assert mismatch.json()["error"] == "Bad Request"


async def test_login_sets_cookies_and_returns_the_user(client: AsyncClient) -> None:
    response = await login(client)

    body = response.json()
    assert body["user"]["email"] == ADMIN_EMAIL
    assert body["accessToken"]
    assert client.cookies.get("access_token") == body["accessToken"]
    assert client.cookies.get("refresh_token")
    set_cookie = ", ".join(response.headers.get_list("set-cookie"))
    assert "HttpOnly" in set_cookie
    assert "SameSite=lax" in set_cookie


async def test_login_rejects_bad_credentials(client: AsyncClient) -> None:
    wrong_password = await client.post(
        "/api/login", json={"email": ADMIN_EMAIL, "password": "nope-nope"}
    )
    unknown_user = await client.post(
        "/api/login", json={"email": "ghost@mail.com", "password": PASSWORD}
    )

    for response in (wrong_password, unknown_user):
        assert response.status_code == 400
        assert response.json()["message"] == "Invalid credentials"


async def test_login_registers_the_client_device(
    client: AsyncClient, db: AsyncSession
) -> None:
    instance_id = uuid.uuid4()
    await login(
        client,
        appInstanceId=str(instance_id),
        platform="ios",
        model="iPhone",
        locale="en-US",
    )

    device = await db.scalar(
        select(Device).where(Device.app_instance_id == instance_id)
    )
    assert device is not None
    assert (device.platform, device.model, device.locale) == ("ios", "iPhone", "en-US")
    session = await db.scalar(select(Session).where(Session.device_id == device.id))
    assert session is not None


async def test_current_user_includes_role_permissions(
    admin_client: AsyncClient,
) -> None:
    response = await admin_client.get("/api/user")

    assert response.status_code == 200
    body = response.json()
    assert body["email"] == ADMIN_EMAIL
    assert {p["name"] for p in body["role"]["permissions"]} == {
        "view_users",
        "edit_users",
        "view_roles",
        "edit_roles",
    }


async def test_current_user_accepts_a_bearer_token(client: AsyncClient) -> None:
    token = (await login(client)).json()["accessToken"]
    client.cookies.clear()

    response = await client.get(
        "/api/user", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200


async def test_protected_routes_require_a_valid_session(client: AsyncClient) -> None:
    assert (await client.get("/api/user")).status_code == 401

    forged = create_access_token(uuid.uuid4(), uuid.uuid4())
    response = await client.get(
        "/api/user", headers={"Authorization": f"Bearer {forged}"}
    )
    assert response.status_code == 401
    assert response.json() == {
        "statusCode": 401,
        "message": "Unauthorized",
        "error": "Unauthorized",
    }


async def test_refresh_rotates_tokens_and_rejects_the_old_one(
    client: AsyncClient,
) -> None:
    await login(client)
    old_refresh = client.cookies.get("refresh_token")
    old_access = client.cookies.get("access_token")

    response = await client.post("/api/token/refresh")

    assert response.status_code == 201
    assert response.json() == {"ok": True}
    assert client.cookies.get("refresh_token") != old_refresh
    assert client.cookies.get("access_token") != old_access
    assert (await client.get("/api/user")).status_code == 200

    client.cookies.set("refresh_token", old_refresh)
    reused = await client.post("/api/token/refresh")
    assert reused.status_code == 401


async def test_refresh_requires_a_refresh_token(client: AsyncClient) -> None:
    missing = await client.post("/api/token/refresh")
    assert missing.status_code == 401

    # An access token is not accepted as a refresh token.
    access = (await login(client)).json()["accessToken"]
    client.cookies.set("refresh_token", access)
    wrong_type = await client.post("/api/token/refresh")
    assert wrong_type.status_code == 401


async def test_logout_revokes_the_session(client: AsyncClient) -> None:
    access = (await login(client)).json()["accessToken"]
    refresh = client.cookies.get("refresh_token")

    response = await client.post("/api/logout")

    assert response.status_code == 201
    assert response.json() == {"message": "Success"}
    assert client.cookies.get("access_token") is None
    # The old tokens stop working right away.
    me = await client.get("/api/user", headers={"Authorization": f"Bearer {access}"})
    assert me.status_code == 401
    client.cookies.set("refresh_token", refresh)
    assert (await client.post("/api/token/refresh")).status_code == 401
