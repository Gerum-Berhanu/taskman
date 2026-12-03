"""HTTP-boundary DTOs (request/response contracts)."""

from app.auth.schemas import (
    AccessTokenResponse,
    LoginCredentials,
    RegisterPendingResponse,
    UserCreateResponse,
)
from app.tasks.schemas import (
    TaskCreate,
    TaskRead,
    TaskStatus,
    TaskSummaryRead,
    TaskUpdate,
)
from app.users.schemas import UserCreate, UserRead
from app.workspaces.schemas import WorkspaceCreate, WorkspaceRead
from app.workspace_members.schemas import (
    WorkspaceMemberCreate,
    WorkspaceMemberRead,
    WorkspaceMemberRole,
)

__all__ = [
    "AccessTokenResponse",
    "LoginCredentials",
    "RegisterPendingResponse",
    "TaskCreate",
    "TaskRead",
    "TaskStatus",
    "TaskSummaryRead",
    "TaskUpdate",
    "UserCreate",
    "UserCreateResponse",
    "UserRead",
    "WorkspaceCreate",
    "WorkspaceMemberCreate",
    "WorkspaceMemberRead",
    "WorkspaceMemberRole",
    "WorkspaceRead",
]
