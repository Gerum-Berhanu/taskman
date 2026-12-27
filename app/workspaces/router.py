"""Workspaces HTTP endpoints."""

from fastapi import APIRouter, Depends
from pydantic import UUID4
from starlette.status import HTTP_201_CREATED

from app.auth.dependencies import CurrentUserDep, get_current_user
from app.infrastructure.database.dependencies import UowDep
from app.rate_limit.dependencies import DomainReadLimit, DomainWriteLimit
from app.workspace_members import service as members_service
from app.workspace_members.dependencies import RequireRole
from app.workspace_members.schemas import (
    MemberInfoRead,
    WorkspaceMemberCreate,
    WorkspaceMemberRead,
    WorkspaceMemberRole,
)
from app.workspaces import service as workspaces_service
from app.workspaces.schemas import WorkspaceCreate, WorkspaceRead

router = APIRouter(
    prefix="/workspaces",
    tags=["workspaces"],
    dependencies=[Depends(get_current_user, scope="function")],
)


@router.post(
    "",
    response_model=WorkspaceRead,
    status_code=HTTP_201_CREATED,
    dependencies=[DomainWriteLimit],
)
async def create_workspace(
    payload: WorkspaceCreate,
    current_user: CurrentUserDep,
    uow: UowDep,
) -> WorkspaceRead:
    """Create a workspace and make the caller owner."""
    return await workspaces_service.create(uow, payload, current_user.id)


@router.get("", response_model=list[WorkspaceRead], dependencies=[DomainReadLimit])
async def list_workspaces(
    current_user: CurrentUserDep,
    uow: UowDep,
) -> list[WorkspaceRead]:
    return await workspaces_service.list_by_user(uow, current_user.id)


@router.get(
    "/{workspace_id}/members",
    response_model=list[MemberInfoRead],
    dependencies=[
        DomainReadLimit,
        Depends(RequireRole(WorkspaceMemberRole.VIEWER)),
    ],
)
async def list_workspace_members(
    workspace_id: UUID4,
    uow: UowDep,
) -> list[MemberInfoRead]:
    """List members with their emails and roles. Requires viewer or higher."""
    return await members_service.list_members_info(uow, workspace_id)


@router.post(
    "/{workspace_id}/members",
    response_model=WorkspaceMemberRead,
    status_code=HTTP_201_CREATED,
    dependencies=[
        DomainWriteLimit,
        Depends(RequireRole(WorkspaceMemberRole.OWNER)),
    ],
)
async def add_workspace_member(
    workspace_id: UUID4,
    payload: WorkspaceMemberCreate,
    uow: UowDep,
) -> WorkspaceMemberRead:
    """Add a member with the given role. Requires owner."""
    return await members_service.create(uow, workspace_id, payload)
