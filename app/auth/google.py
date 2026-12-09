"""Server-side verification of Google ID tokens."""

from dataclasses import dataclass

from fastapi import HTTPException
from fastapi.concurrency import run_in_threadpool
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token

from app.core.config import settings


@dataclass(frozen=True)
class GoogleProfile:
    sub: str
    email: str
    first_name: str
    last_name: str
    picture: str | None


def _verify(token: str) -> dict:
    return id_token.verify_oauth2_token(
        token, google_requests.Request(), audience=settings.google_client_id
    )


async def verify_id_token(token: str) -> GoogleProfile:
    if not settings.google_client_id:
        raise HTTPException(status_code=503, detail="Google SSO is not configured")
    try:
        # google-auth is synchronous (it may fetch Google's public keys).
        claims = await run_in_threadpool(_verify, token)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid Google token") from None

    email = claims.get("email")
    if not email or not claims.get("email_verified"):
        raise HTTPException(status_code=400, detail="Unverified Google account")
    return GoogleProfile(
        sub=claims["sub"],
        email=email.strip().lower(),
        first_name=claims.get("given_name") or "Google",
        last_name=claims.get("family_name") or "User",
        picture=claims.get("picture"),
    )
