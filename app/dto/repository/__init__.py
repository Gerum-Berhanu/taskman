"""Persistence-layer DTOs (*Record / *CreateData / *UpdateData)."""

from app.dto.repository.task import TaskCreateData, TaskRecord, TaskUpdateData
from app.dto.repository.workspace import WorkspaceCreateData, WorkspaceRecord
from app.dto.repository.workspace_member import (
    WorkspaceMemberCreateData,
    WorkspaceMemberRecord,
)

__all__ = [
    "TaskCreateData",
    "TaskRecord",
    "TaskUpdateData",
    "WorkspaceCreateData",
    "WorkspaceMemberCreateData",
    "WorkspaceMemberRecord",
    "WorkspaceRecord",
]
