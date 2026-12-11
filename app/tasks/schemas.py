"""Pydantic request and response schemas for tasks."""

from enum import Enum
from typing import Annotated

from pydantic import UUID4, BaseModel, Field

from app.core.config import settings
from app.core.timeutils import UtcDatetime


class TaskStatus(str, Enum):
    pending = "pending"
    in_progress = "in_progress"
    completed = "completed"


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=5000)
    due_date: UtcDatetime | None = None
    assigned_user_id: UUID4 | None = None


TaskCreateBatch = Annotated[
    list[TaskCreate],
    Field(min_length=1, max_length=settings.task_bulk_max_items)
]


TaskDeleteBatch = Annotated[
    list[UUID4],
    Field(min_length=1, max_length=settings.task_bulk_max_items)
]


class TaskRead(BaseModel):
    id: UUID4
    title: str
    description: str | None
    status: TaskStatus
    due_date: UtcDatetime | None
    workspace_id: UUID4
    assigned_user_id: UUID4 | None
    created_at: UtcDatetime
    updated_at: UtcDatetime | None


class TaskUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=5000)
    status: TaskStatus | None = None
    due_date: UtcDatetime | None = None
    assigned_user_id: UUID4 | None = None


class TaskSummaryRead(BaseModel):
    workspace_id: UUID4
    total: int
    pending: int
    in_progress: int
    completed: int
