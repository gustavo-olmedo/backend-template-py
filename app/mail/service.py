"""Render MJML (Jinja2) templates and send them over SMTP.

MAIL_TRANSPORT:
  smtp://user:pass@host:587   STARTTLS when the server offers it
  smtps://user:pass@host:465  implicit TLS
  console                     log instead of sending (development and tests)
"""

import html
import logging
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage
from functools import lru_cache
from pathlib import Path
from urllib.parse import unquote, urlsplit

import aiosmtplib
from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape
from mjml import mjml_to_html

from app.core.config import settings

logger = logging.getLogger(__name__)

TEMPLATES_DIR = Path(__file__).parent / "templates"


@dataclass(frozen=True)
class RenderedMail:
    html: str
    text: str


@dataclass(frozen=True)
class SentMail:
    to: str
    subject: str
    html: str
    text: str


# Mail "sent" with the console transport, newest last. Handy in tests.
outbox: list[SentMail] = []


@lru_cache
def _environment() -> Environment:
    return Environment(
        loader=FileSystemLoader(TEMPLATES_DIR),
        autoescape=select_autoescape(["j2"]),
        undefined=StrictUndefined,
        auto_reload=not settings.is_production,
    )


def _to_text(rendered_html: str) -> str:
    body = re.sub(r"(?is)<(head|style|script)\b.*?</\1>", " ", rendered_html)
    body = re.sub(r"(?s)<!--.*?-->", " ", body)
    body = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|h\d)>", "\n", body)
    body = html.unescape(re.sub(r"<[^>]+>", " ", body))
    lines = (re.sub(r"[ \t\xa0]+", " ", line).strip() for line in body.splitlines())
    return "\n".join(line for line in lines if line)


def render(template: str, **context: object) -> RenderedMail:
    base_context = {
        "app_name": settings.mail_app_name,
        "company_name": settings.mail_company_name,
        "year": datetime.now(UTC).year,
        "unsubscribe_url": None,
    }
    mjml = (
        _environment()
        .get_template(f"{template}.mjml.j2")
        .render(**base_context, **context)
    )
    result = mjml_to_html(mjml)
    if result.errors:
        logger.warning("MJML errors in %s: %s", template, result.errors)
    return RenderedMail(html=result.html, text=_to_text(result.html))


async def send(to: str, subject: str, template: str, **context: object) -> None:
    rendered = render(template, **context)
    transport = settings.mail_transport.strip()

    if transport == "console":
        outbox.append(SentMail(to, subject, rendered.html, rendered.text))
        logger.info("Mail to %s: %s\n%s", to, subject, rendered.text)
        return

    message = EmailMessage()
    message["From"] = settings.mail_from
    message["To"] = to
    message["Subject"] = subject
    message.set_content(rendered.text)
    message.add_alternative(rendered.html, subtype="html")

    url = urlsplit(transport)
    if url.scheme not in ("smtp", "smtps") or not url.hostname:
        raise ValueError(f"Unsupported MAIL_TRANSPORT: {url.scheme}://...")
    await aiosmtplib.send(
        message,
        hostname=url.hostname,
        port=url.port or (465 if url.scheme == "smtps" else 587),
        username=unquote(url.username) if url.username else None,
        password=unquote(url.password) if url.password else None,
        use_tls=url.scheme == "smtps",
        validate_certs=settings.environment != "development",
    )


async def send_safely(to: str, subject: str, template: str, **context: object) -> None:
    """Background-task wrapper: log failures instead of raising."""
    try:
        await send(to, subject, template, **context)
    except Exception:
        logger.exception("Failed to send %r mail to %s", template, to)


async def send_invite(to: str, link: str) -> None:
    await send_safely(to, "Set up your password", "invite", link=link)


async def send_reset(to: str, link: str) -> None:
    await send_safely(to, "Reset your password", "reset_password", link=link)
