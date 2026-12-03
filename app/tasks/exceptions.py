"""Task domain errors."""

from starlette.status import HTTP_400_BAD_REQUEST, HTTP_404_NOT_FOUND

from app.exceptions import AppError


class AssigneeNotInWorkspaceError(AppError):
    status_code = HTTP_400_BAD_REQUEST
    detail = "Assignee is not a member of the workspace"


class TaskNotFoundError(AppError):
    status_code = HTTP_404_NOT_FOUND
    detail = "Task not found"
