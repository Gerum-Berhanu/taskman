"""Persistence-layer DTOs (*Record / *CreateData / *UpdateData)."""

from app.dto.repository.task import TaskCreateData, TaskRecord, TaskUpdateData

__all__ = [
    "TaskCreateData",
    "TaskRecord",
    "TaskUpdateData",
]
