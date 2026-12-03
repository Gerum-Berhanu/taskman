"""Dependency injection wiring for remaining class-based services."""

from typing import Annotated

from fastapi import Depends

from app.dependencies.infra import UowDep
from app.services.task import TaskService
from app.services.workspace import WorkspaceService
from app.services.workspace_member import WorkspaceMemberService

def get_task_service(uow: UowDep) -> TaskService:
    """Build a TaskService for the current request."""
    return TaskService(uow)


def get_workspace_service(uow: UowDep) -> WorkspaceService:
    """Build a WorkspaceService for the current request."""
    return WorkspaceService(uow)


def get_workspace_member_service(uow: UowDep) -> WorkspaceMemberService:
    """Build a WorkspaceMemberService for the current request."""
    return WorkspaceMemberService(uow)


TaskServiceDep = Annotated[TaskService, Depends(get_task_service)]
WorkspaceServiceDep = Annotated[WorkspaceService, Depends(get_workspace_service)]
WorkspaceMemberServiceDep = Annotated[
    WorkspaceMemberService, Depends(get_workspace_member_service)
]
