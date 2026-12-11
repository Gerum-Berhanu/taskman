"""Pydantic request and response schemas for users."""

from pydantic import UUID4, BaseModel, EmailStr, Field

from app.core.timeutils import UtcDatetime


class UserBase(BaseModel):
    email: EmailStr = Field(max_length=254)


class UserCreate(UserBase):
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
