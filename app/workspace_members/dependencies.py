"""Workspace RBAC helpers and FastAPI dependency for minimum role checks."""

from typing import Annotated

from fastapi import Path
from pydantic import UUID4

from app.auth.dependencies import CurrentUserDep
from app.infrastructure.database.dependencies import UowDep
from app.workspace_members import service as members_service
from app.workspace_members.schemas import WorkspaceMemberRole
from app.workspaces.exceptions import WorkspaceForbiddenError


_ROLE_RANK: dict[WorkspaceMemberRole, int] = {
    WorkspaceMemberRole.VIEWER: 1,
    WorkspaceMemberRole.EDITOR: 2,
    WorkspaceMemberRole.OWNER: 3,
}


def role_at_least(actual: WorkspaceMemberRole, required: WorkspaceMemberRole) -> bool:
    """Return True if actual role meets or exceeds the required rank."""
    return _ROLE_RANK[actual] >= _ROLE_RANK[required]


class RequireRole:
    """Dependency that rejects callers below a minimum workspace role."""

    def __init__(self, minimum: WorkspaceMemberRole) -> None:
        self.minimum = minimum

    async def __call__(
        self,
        workspace_id: Annotated[UUID4, Path()],
        current_user: CurrentUserDep,
        uow: UowDep,
    ) -> None:
        role = await members_service.get_role(uow, workspace_id, current_user.id)
        if not role_at_least(role, self.minimum):
            raise WorkspaceForbiddenError
