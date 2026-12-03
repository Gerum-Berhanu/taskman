"""Compatibility exports for infrastructure dependencies."""

from app.infrastructure.database.dependencies import (
    SessionDep,
    UowDep,
    get_session,
    get_uow,
)

__all__ = ["SessionDep", "UowDep", "get_session", "get_uow"]
