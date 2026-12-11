from pydantic import UUID4, BaseModel, Field

from app.core.config import settings
from app.core.timeutils import UtcDatetime
from app.users.schemas import UserBase


class LoginCredentials(UserBase):
    password: str


class RegistrationPendingData(BaseModel):
    """Ticket payload for OperationResponse data after registration start."""

    registration_id: UUID4


class RegisterVerify(BaseModel):
    registration_id: UUID4
    otp: str = Field(
        min_length=settings.registration_otp_length,
        max_length=settings.registration_otp_length,
        pattern=rf"^\d{{{settings.registration_otp_length}}}$",
        description="Digits-only registration verification code",
        examples=["1" * settings.registration_otp_length],
    )


class AccessTokenResponse(BaseModel):
    """Access token in the JSON body; refresh is delivered via HttpOnly cookie."""

    access_token: str
    token_type: str = "bearer"


class ClientSessionRead(BaseModel):
    id: UUID4
    device_id: UUID4
    user_agent: str | None
    ip_address: str | None
    created_at: UtcDatetime
    rotated_at: UtcDatetime | None = Field(
        description="Last refresh-token rotation; null if never rotated",
    )
    expires_at: UtcDatetime
    is_current: bool = Field(
        default=False,
        description="True when this session matches the caller's device cookie",
    )
