"""Workspace membership errors."""

from starlette.status import HTTP_409_CONFLICT

from app.exceptions import AppError


class MembershipAlreadyExistsError(AppError):
    status_code = HTTP_409_CONFLICT
    detail = "Member is already in the workspace"
