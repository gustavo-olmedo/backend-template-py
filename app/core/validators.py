from typing import Annotated

from pydantic import AfterValidator, EmailStr, StringConstraints

from app.core.security import BCRYPT_MAX_BYTES


def _check_password(value: str) -> str:
    if len(value) < 8:
        raise ValueError("Password must be at least 8 characters")
    if len(value.encode()) > BCRYPT_MAX_BYTES:
        raise ValueError(f"Password must be at most {BCRYPT_MAX_BYTES} bytes")
    return value


Password = Annotated[str, AfterValidator(_check_password)]
Email = Annotated[EmailStr, AfterValidator(lambda v: v.strip().lower())]
NonEmptyStr = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
ShortStr = Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)]
