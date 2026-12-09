from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import password_tokens
from app.mail import service as mail
from app.mail.service import render
from app.models import User
from tests.conftest import REGULAR_EMAIL, login

NEW_PASSWORD = "BrandNewPass1!"


@pytest.fixture(autouse=True)
def clear_outbox() -> None:
    mail.outbox.clear()


def token_from_last_mail() -> tuple[str, str]:
    link = next(
        word for word in mail.outbox[-1].text.split() if "set-password?" in word
    )
    query = parse_qs(urlsplit(link).query)
    return query["token"][0], query["type"][0]


def test_templates_render_html_and_plain_text() -> None:
    rendered = render("reset_password", link="https://app.test/set?token=a&type=b")

    assert "<html" in rendered.html
    assert "Reset your password" in rendered.text
    assert "https://app.test/set?token=a&type=b" in rendered.text
    assert "{" not in rendered.text  # no leftover CSS from <style>


async def test_forgot_password_sends_a_reset_link(client: AsyncClient) -> None:
    response = await client.post(
        "/api/forgot-password", json={"email": REGULAR_EMAIL.upper()}
    )

    assert response.status_code == 201
    assert response.json() == {
        "ok": True,
        "message": "If that email exists, we sent a reset link.",
    }
    assert [m.to for m in mail.outbox] == [REGULAR_EMAIL]
    assert mail.outbox[0].subject == "Reset your password"
    assert token_from_last_mail()[1] == "reset"


async def test_forgot_password_does_not_reveal_unknown_emails(
    client: AsyncClient,
) -> None:
    response = await client.post(
        "/api/forgot-password", json={"email": "ghost@mail.com"}
    )

    assert response.status_code == 201
    assert response.json()["ok"] is True
    assert mail.outbox == []


async def test_reset_sets_the_password_once_and_signs_out_everywhere(
    client: AsyncClient,
) -> None:
    await login(client, REGULAR_EMAIL)
    await client.post("/api/forgot-password", json={"email": REGULAR_EMAIL})
    token, type_ = token_from_last_mail()

    payload = {
        "token": token,
        "type": type_,
        "password": NEW_PASSWORD,
        "passwordConfirm": NEW_PASSWORD,
    }
    response = await client.post("/api/set-password", json=payload)

    assert response.status_code == 201
    assert response.json() == {"ok": True, "message": "Password updated"}
    # Existing sessions were revoked by the reset.
    assert (await client.get("/api/user")).status_code == 401
    await login(client, REGULAR_EMAIL, NEW_PASSWORD)

    reused = await client.post("/api/set-password", json=payload)
    assert reused.status_code == 400
    assert reused.json()["message"] == "This link was already used."


async def test_set_password_rejects_bad_links_and_passwords(
    client: AsyncClient, db: AsyncSession
) -> None:
    user = await db.scalar(select(User).where(User.email == REGULAR_EMAIL))
    expired = await password_tokens.issue(db, user, "reset", ttl=timedelta(-1))
    invite = await password_tokens.issue(db, user, "invite")
    await db.commit()

    async def attempt(token: str, type_: str = "reset", password: str = NEW_PASSWORD):
        return await client.post(
            "/api/set-password",
            json={
                "token": token,
                "type": type_,
                "password": password,
                "passwordConfirm": password,
            },
        )

    assert (await attempt(expired)).json()["message"] == "Link expired."
    wrong_type = await attempt(invite, "reset")
    assert wrong_type.json()["message"] == "Invalid or already used link."
    assert (await attempt(invite, "invite", "short")).status_code == 400
    assert (await attempt(invite, "other")).status_code == 400
    assert (await attempt(invite, "invite")).status_code == 201
