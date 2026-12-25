"""Authentication and session errors."""

from starlette.status import (
    HTTP_401_UNAUTHORIZED,
    HTTP_404_NOT_FOUND,
    HTTP_409_CONFLICT,
)

from app.exceptions import AppError


class InvalidCredentialsError(AppError):
    status_code = HTTP_401_UNAUTHORIZED
    detail = "Incorrect email or password"
    headers = {"WWW-Authenticate": "Bearer"}


class InvalidTokenError(AppError):
    status_code = HTTP_401_UNAUTHORIZED
    detail = "Could not validate credentials"
    headers = {"WWW-Authenticate": "Bearer"}


class LoginConflictError(AppError):
    status_code = HTTP_409_CONFLICT
    detail = "Could not complete login"


class SessionNotFoundError(AppError):
    status_code = HTTP_404_NOT_FOUND
    detail = "Session not found"
