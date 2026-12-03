"""Workspace errors."""

from starlette.status import HTTP_403_FORBIDDEN

from app.exceptions import AppError


class WorkspaceForbiddenError(AppError):
    status_code = HTTP_403_FORBIDDEN
    detail = "Insufficient workspace permissions"
