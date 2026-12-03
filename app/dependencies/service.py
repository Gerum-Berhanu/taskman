"""Dependency injection wiring for remaining class-based services."""

from typing import Annotated

from fastapi import Depends

from app.dependencies.infra import UowDep
from app.services.task import TaskService

def get_task_service(uow: UowDep) -> TaskService:
    """Build a TaskService for the current request."""
    return TaskService(uow)


TaskServiceDep = Annotated[TaskService, Depends(get_task_service)]
