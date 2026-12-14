"""Shared application errors and HTTP exception handlers."""

import logging

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.status import (
    HTTP_400_BAD_REQUEST,
    HTTP_429_TOO_MANY_REQUESTS,
    HTTP_503_SERVICE_UNAVAILABLE,
)

from app.core.request_context import request_id_ctx
from app.observability.events.http import APP_ERROR, UNHANDLED_ERROR, VALIDATION_ERROR
from app.observability.log_event import EventLogger


logger = EventLogger(__name__)


class AppError(Exception):
    """Base domain error carrying HTTP status, detail, and optional headers."""

    status_code: int = 500
    detail: str = "Something went wrong"
    headers: dict[str, str] | None = None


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
    """Map AppError to its status and headers, validation errors to 422, and other errors to a generic 500."""

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        level = logging.WARNING if exc.status_code < 500 else logging.ERROR
        logger.log(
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
        # Request-id middleware context is already gone here; rebind for this log line.
        rid_ctx = request_id_ctx.set(rid)
        detail = "Something went wrong"
        try:
            logger.error(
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
        default_detail = "Invalid request"
        log_detail = errors[0].get("msg", default_detail) if errors else default_detail
        logger.warning(
            VALIDATION_ERROR,
            actor_id=getattr(request.state, "actor_id", "-"),
            detail=log_detail,
            error_count=len(errors),
        )
        return JSONResponse(
            status_code=422,
            content={"detail": jsonable_encoder(errors)},
        )
