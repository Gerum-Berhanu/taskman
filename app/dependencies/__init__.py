"""FastAPI dependency injection call-site API."""

from app.auth.dependencies import CurrentUserDep, get_current_user
from app.dependencies.infra import SessionDep, UowDep, get_session, get_uow
from app.dependencies.rate_limit import (
    AuthLoginLimit,
    AuthLogoutLimit,
    AuthRefreshLimit,
    AuthRegisterLimit,
    AuthRegisterVerifyLimit,
    DomainExportLimit,
    DomainReadLimit,
    DomainWriteLimit,
    RequireIPLimit,
    RequireUserLimit,
    SCOPES,
)
from app.dependencies.rbac import RequireRole, role_at_least
from app.dependencies.service import (
    TaskServiceDep,
    WorkspaceMemberServiceDep,
    WorkspaceServiceDep,
)

__all__ = [
    "AuthLoginLimit",
    "AuthLogoutLimit",
    "AuthRefreshLimit",
    "AuthRegisterLimit",
    "AuthRegisterVerifyLimit",
    "CurrentUserDep",
    "DomainExportLimit",
    "DomainReadLimit",
    "DomainWriteLimit",
    "RequireIPLimit",
    "RequireRole",
    "RequireUserLimit",
    "SCOPES",
    "SessionDep",
    "TaskServiceDep",
    "UowDep",
    "WorkspaceMemberServiceDep",
    "WorkspaceServiceDep",
    "get_current_user",
    "get_session",
    "get_uow",
    "role_at_least",
]
