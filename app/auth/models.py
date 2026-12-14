from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlmodel import Field

from app.core.config import settings
from app.core.timeutils import UTCDateTime, utcnow
from app.models import BaseTable


class RefreshToken(BaseTable, table=True):
    __tablename__: str = "refresh_tokens"

    client_session_id: UUID = Field(
        foreign_key="client_sessions.id", ondelete="CASCADE", index=True
    )
    token_hash: str = Field(unique=True)


class ClientSession(BaseTable, table=True):
    """One login on one device.

    Attributes:
        active_token_id: The only refresh token still accepted. Any other token for
            this session is treated as reuse.
    """

    __tablename__: str = "client_sessions"

    user_id: UUID = Field(foreign_key="users.id", ondelete="CASCADE", index=True)
    active_token_id: UUID | None = Field(
        default=None, foreign_key="refresh_tokens.id", ondelete="SET NULL", unique=True
    )
    device_id: UUID = Field(default_factory=uuid4, unique=True)
    rotated_at: datetime | None = Field(default=None, sa_type=UTCDateTime)
    expires_at: datetime = Field(
        default_factory=lambda: (
            utcnow() + timedelta(minutes=settings.refresh_token_expire_minutes)
        ),
        sa_type=UTCDateTime,
        index=True,
    )
    user_agent: str | None = Field(default=None, max_length=512)
    ip_address: str | None = Field(default=None, max_length=45)
