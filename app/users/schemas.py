"""Pydantic request and response schemas for users."""

from typing import Any

from pydantic import UUID4, BaseModel, EmailStr, Field

from app.core.config import settings
from app.core.timeutils import UtcDatetime


_SIGNUP_EMAIL_DESCRIPTION = (
    "Must use a server-allowed domain when an allowlist is configured; "
    "unrestricted when the allowlist is empty"
)


def _user_create_email_json_schema(schema: dict[str, Any]) -> None:
    """Attach live allowlist domains to OpenAPI when configured."""
    allowed = sorted(settings.allowed_email_domains)
    if allowed:
        schema["description"] = (
            f"{_SIGNUP_EMAIL_DESCRIPTION}. Allowed: {', '.join(allowed)}"
        )
    else:
        schema["description"] = _SIGNUP_EMAIL_DESCRIPTION


class UserBase(BaseModel):
    email: EmailStr = Field(max_length=254)


class UserCreate(UserBase):
    email: EmailStr = Field(
        max_length=254,
        json_schema_extra=_user_create_email_json_schema,
    )
    password: str = Field(min_length=8)


class UserRead(UserBase):
    id: UUID4
    is_active: bool = Field(
        description=(
            "Account enabled for authentication; inactive users cannot "
            "log in or refresh"
        ),
    )
    created_at: UtcDatetime
