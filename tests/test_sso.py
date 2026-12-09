import pytest
from fastapi import HTTPException
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import google
from app.auth.google import GoogleProfile
from app.models import AuthIdentity, User
from tests.conftest import REGULAR_EMAIL


@pytest.fixture
def google_profile(monkeypatch: pytest.MonkeyPatch) -> dict[str, GoogleProfile]:
    """Maps fake ID tokens to the profile Google would return."""
    profiles: dict[str, GoogleProfile] = {}

    async def fake_verify(token: str) -> GoogleProfile:
        if token not in profiles:
            raise HTTPException(status_code=400, detail="Invalid Google token")
        return profiles[token]

    monkeypatch.setattr(google, "verify_id_token", fake_verify)
    return profiles


def profile(sub: str, email: str) -> GoogleProfile:
    return GoogleProfile(
        sub=sub,
        email=email,
        first_name="Grace",
        last_name="Hopper",
        picture="https://example.com/grace.png",
    )


async def test_sso_creates_a_regular_user(
    client: AsyncClient, google_profile: dict, db: AsyncSession
) -> None:
    google_profile["token-1"] = profile("google-sub-1", "grace@mail.com")

    response = await client.post("/api/sso/google", json={"idToken": "token-1"})

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["user"]["email"] == "grace@mail.com"
    assert body["user"]["avatarUrl"] == "https://example.com/grace.png"
    assert body["user"]["role"]["name"] == "regular"
    assert client.cookies.get("refresh_token")
    assert (await client.get("/api/user")).status_code == 200


async def test_sso_links_existing_accounts(
    client: AsyncClient, google_profile: dict, db: AsyncSession
) -> None:
    google_profile["by-email"] = profile("google-sub-2", REGULAR_EMAIL)
    first = await client.post("/api/sso/google", json={"idToken": "by-email"})
    assert first.json()["user"]["email"] == REGULAR_EMAIL

    # Later the Google account reports another email: the link still wins.
    google_profile["changed-email"] = profile("google-sub-2", "new-address@mail.com")
    second = await client.post("/api/sso/google", json={"idToken": "changed-email"})

    assert second.json()["user"]["id"] == first.json()["user"]["id"]
    identities = (
        await db.scalars(select(AuthIdentity).where(AuthIdentity.provider == "google"))
    ).all()
    assert len(identities) == 1
    assert (
        await db.scalar(select(User).where(User.email == "new-address@mail.com"))
        is None
    )


async def test_sso_rejects_invalid_tokens(
    client: AsyncClient, google_profile: dict
) -> None:
    response = await client.post("/api/sso/google", json={"idToken": "forged"})

    assert response.status_code == 400
    assert response.json()["message"] == "Invalid Google token"


async def test_unverified_google_emails_are_rejected(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        google,
        "_verify",
        lambda _token: {"sub": "1", "email": "a@b.c", "email_verified": False},
    )

    with pytest.raises(HTTPException) as error:
        await google.verify_id_token("token")

    assert error.value.detail == "Unverified Google account"
