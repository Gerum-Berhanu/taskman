from datetime import datetime
from uuid import UUID

from sqlmodel import Field

from app.core.timeutils import UTCDateTime
from app.models import BaseTable


class Task(BaseTable, table=True):
    __tablename__: str = "tasks"

    title: str = Field(max_length=255)
    description: str | None = Field(default=None, max_length=5000)
    status: str = Field(default="pending")
    due_date: datetime | None = Field(default=None, sa_type=UTCDateTime)
    workspace_id: UUID = Field(
        foreign_key="workspaces.id", ondelete="CASCADE", index=True
    )
    assigned_user_id: UUID | None = Field(
        default=None, foreign_key="users.id", ondelete="SET NULL"
    )
    updated_at: datetime | None = Field(default=None, sa_type=UTCDateTime)
