"""Workspace RBAC helpers and FastAPI dependency for minimum role checks."""

from typing import Annotated

from fastapi import Path
from pydantic import UUID4

from app.exceptions import WorkspaceForbiddenError
from app.auth.dependencies import CurrentUserDep
from app.dependencies.service import WorkspaceMemberServiceDep
from app.dto.api.workspace_member import WorkspaceMemberRole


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
        member_service: WorkspaceMemberServiceDep,
    ) -> None:
        role = await member_service.get_role(workspace_id, current_user.id)
        if not role_at_least(role, self.minimum):
            raise WorkspaceForbiddenError
