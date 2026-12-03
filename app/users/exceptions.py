"""User and registration errors."""

from starlette.status import HTTP_400_BAD_REQUEST, HTTP_404_NOT_FOUND, HTTP_409_CONFLICT

from app.exceptions import AppError


class EmailAlreadyRegisteredError(AppError):
    status_code = HTTP_409_CONFLICT
    detail = "Account with this email already exists"


class InvalidEmailDomainError(AppError):
    status_code = HTTP_400_BAD_REQUEST
    detail = "Email domain is not allowed"


class RegistrationOtpAttemptsExceededError(AppError):
    status_code = HTTP_400_BAD_REQUEST
    detail = "Registration attempts exceeded"


class RegistrationOtpInvalidError(AppError):
    status_code = HTTP_400_BAD_REQUEST
    detail = "Invalid or expired registration code"


class UserNotFoundError(AppError):
    status_code = HTTP_404_NOT_FOUND
    detail = "User not found"
