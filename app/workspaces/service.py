"""Workspace use cases and queries."""

from uuid import UUID

from sqlmodel import col, select

from app.infrastructure.database.unit_of_work import UnitOfWork
from app.observability.events.domain import WORKSPACE_CREATED
from app.observability.log_event import EventLogger
from app.workspace_members import service as members_service
from app.workspace_members.schemas import (
    WorkspaceMemberCreate,
    WorkspaceMemberRole,
)
from app.workspaces.exceptions import WorkspaceForbiddenError
from app.workspaces.models import Workspace
from app.workspaces.schemas import WorkspaceCreate, WorkspaceRead


logger = EventLogger(__name__)


def _to_read(workspace: Workspace) -> WorkspaceRead:
    return WorkspaceRead.model_validate(workspace, from_attributes=True)


async def create(
    uow: UnitOfWork, payload: WorkspaceCreate, user_id: UUID
) -> WorkspaceRead:
    """Create a workspace and add user_id as its owner."""
    workspace = Workspace(name=payload.name)
    uow.session.add(workspace)
    await uow.session.flush()
    await uow.session.refresh(workspace)
    await members_service.create(
        uow,
        workspace.id,
        WorkspaceMemberCreate(user_id=user_id, role=WorkspaceMemberRole.OWNER),
    )
    logger.info(
        WORKSPACE_CREATED,
        after_commit=uow,
        workspace_id=workspace.id,
        owner_id=user_id,
    )
    return _to_read(workspace)


async def get(uow: UnitOfWork, workspace_id: UUID) -> WorkspaceRead:
    """Return the workspace. Missing workspace is treated as forbidden, not not-found."""
    workspace = await uow.session.get(Workspace, workspace_id)
    if workspace is None:
        raise WorkspaceForbiddenError
    return _to_read(workspace)


async def list_by_user(uow: UnitOfWork, user_id: UUID) -> list[WorkspaceRead]:
    memberships = await members_service.list_user_memberships(uow, user_id)
    if not memberships:
        return []
    workspace_ids = {membership.workspace_id for membership in memberships}
    result = await uow.session.exec(
        select(Workspace).where(col(Workspace.id).in_(workspace_ids))
    )
    return [_to_read(workspace) for workspace in result.all()]
