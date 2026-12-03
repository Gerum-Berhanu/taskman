"""Shared application errors and HTTP exception handlers."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.status import (
    HTTP_400_BAD_REQUEST,
    HTTP_401_UNAUTHORIZED,
    HTTP_403_FORBIDDEN,
    HTTP_404_NOT_FOUND,
    HTTP_429_TOO_MANY_REQUESTS,
    HTTP_503_SERVICE_UNAVAILABLE,
)

from app.core.request_context import request_id_ctx
from app.observability.events.http import APP_ERROR, UNHANDLED_ERROR, VALIDATION_ERROR
from app.observability.log_event import log_event


logger = logging.getLogger(__name__)


class AppError(Exception):
    """Base domain error carrying HTTP status, detail, and optional headers."""

    status_code: int = 500
    detail: str = "Something went wrong"
    headers: dict[str, str] | None = None


class InvalidCredentialsError(AppError):
    status_code = HTTP_401_UNAUTHORIZED
    detail = "Incorrect email or password"
    headers = {"WWW-Authenticate": "Bearer"}


class InvalidTokenError(AppError):
    status_code = HTTP_401_UNAUTHORIZED
    detail = "Could not validate credentials"
    headers = {"WWW-Authenticate": "Bearer"}


class SessionNotFoundError(AppError):
    status_code = HTTP_404_NOT_FOUND
    detail = "Session not found"


class AssigneeNotInWorkspaceError(AppError):
    status_code = HTTP_400_BAD_REQUEST
    detail = "Assignee is not a member of the workspace"


class MembershipAlreadyExistsError(AppError):
    status_code = 409
    detail = "Member is already in the workspace"


class TaskNotFoundError(AppError):
    status_code = HTTP_404_NOT_FOUND
    detail = "Task not found"


class WorkspaceForbiddenError(AppError):
    status_code = HTTP_403_FORBIDDEN
    detail = "Insufficient workspace permissions"


class ServiceUnavailableError(AppError):
    status_code = HTTP_503_SERVICE_UNAVAILABLE
    detail = "Service temporarily unavailable"


class RateLimitExceededError(AppError):
    status_code = HTTP_429_TOO_MANY_REQUESTS
    detail = "Too many requests"

    def __init__(self, retry_after: int | float | None = None) -> None:
        if retry_after is not None:
            self.headers = {"Retry-After": str(round(retry_after, 2))}


class UnknownClientError(AppError):
    status_code = HTTP_400_BAD_REQUEST
    detail = "Unknown client address"


def register_exception_handlers(app: FastAPI) -> None:
    """Register application and validation exception handlers."""

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        level = logging.WARNING if exc.status_code < 500 else logging.ERROR
        log_event(
            logger,
            level,
            APP_ERROR,
            actor_id=getattr(request.state, "actor_id", "-"),
            detail=exc.detail,
        )
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.detail},
            headers=exc.headers,
        )

    @app.exception_handler(Exception)
    async def unhandled_error_handler(request: Request, exc: Exception) -> JSONResponse:
        rid = getattr(request.state, "request_id", "-")
        rid_ctx = request_id_ctx.set(rid)
        detail = "Something went wrong"
        try:
            log_event(
                logger,
                logging.ERROR,
                UNHANDLED_ERROR,
                exc_info=True,
                actor_id=getattr(request.state, "actor_id", "-"),
                detail=detail,
            )
        finally:
            request_id_ctx.reset(rid_ctx)
        return JSONResponse(status_code=500, content={"detail": detail})

    @app.exception_handler(RequestValidationError)
    async def validation_error_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = exc.errors()
        if errors:
            err = errors[0]
            msg = err.get("msg", "Invalid request")
            loc = err.get("loc") or ()
            detail = f"{msg} at {loc[-1]}" if loc else msg
        else:
            detail = "Invalid request"
        log_event(
            logger,
            logging.WARNING,
            VALIDATION_ERROR,
            actor_id=getattr(request.state, "actor_id", "-"),
            detail=detail,
        )
        return JSONResponse(status_code=422, content={"detail": detail})
