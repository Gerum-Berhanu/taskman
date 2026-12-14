"""Auth HTTP endpoints."""

from uuid import UUID

from fastapi import APIRouter, Request, Response
from starlette.status import HTTP_201_CREATED, HTTP_202_ACCEPTED, HTTP_204_NO_CONTENT

from app.auth.internal.cookies import (
    DeviceIdCookie,
    RefreshTokenCookie,
    clear_refresh_cookie,
    set_device_cookie,
    set_refresh_cookie,
)
from app.auth import service as auth_service
from app.auth.dependencies import CurrentUserDep
from app.auth.exceptions import InvalidTokenError
from app.infrastructure.database.dependencies import UowDep
from app.rate_limit.dependencies import (
    AuthLoginLimit,
    AuthLogoutLimit,
    AuthRefreshLimit,
    AuthRegisterLimit,
    AuthRegisterVerifyLimit,
    DomainReadLimit,
    DomainWriteLimit,
)
from app.auth.schemas import (
    AccessTokenResponse,
    ClientSessionRead,
    LoginCredentials,
    RegisterVerify,
    RegistrationPendingData,
)
from app.schemas import OperationResponse, OperationStatus
from app.users import service as users_service
from app.users.schemas import UserCreate, UserRead

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post(
    "/register",
    response_model=OperationResponse[RegistrationPendingData],
    status_code=HTTP_202_ACCEPTED,
    dependencies=[AuthRegisterLimit],
)
async def start_registration(
    payload: UserCreate, uow: UowDep
) -> OperationResponse[RegistrationPendingData]:
    """Start signup: email an OTP and return 202 with a pending registration ticket."""
    ticket = await users_service.start_registration(uow, payload)
    return OperationResponse(
        status=OperationStatus.PENDING,
        message="Check your email for a verification code",
        data=RegistrationPendingData(registration_id=ticket),
    )


@router.post(
    "/register/verify",
    response_model=OperationResponse[UserRead],
    status_code=HTTP_201_CREATED,
    dependencies=[AuthRegisterVerifyLimit],
)
async def complete_registration(
    payload: RegisterVerify, uow: UowDep
) -> OperationResponse[UserRead]:
    """Complete signup with registration_id + OTP; returns 201 with the created user."""
    user = await users_service.complete_registration(uow, payload)
    return OperationResponse(
        status=OperationStatus.COMPLETED,
        message="User registered successfully",
        data=user,
    )


@router.post(
    "/login",
    response_model=AccessTokenResponse,
    dependencies=[AuthLoginLimit],
)
async def login_user(
    payload: LoginCredentials,
    uow: UowDep,
    request: Request,
    response: Response,
    device_id: DeviceIdCookie = None,
) -> AccessTokenResponse:
    """Issue an access token in the body and set HttpOnly refresh + device cookies."""
    access, refresh, device = await auth_service.login(
        uow,
        payload.email,
        payload.password,
        device_id,
        user_agent=request.headers.get("user-agent"),
        ip_address=request.client.host if request.client else None,
    )
    set_refresh_cookie(response, refresh)
    set_device_cookie(response, device)
    return AccessTokenResponse(access_token=access)


@router.post(
    "/refresh",
    response_model=AccessTokenResponse,
    dependencies=[AuthRefreshLimit],
)
async def refresh_token(
    response: Response,
    uow: UowDep,
    refresh_token: RefreshTokenCookie = None,
) -> AccessTokenResponse:
    """Rotate the refresh cookie and return a new access token."""
    if not refresh_token:
        raise InvalidTokenError
    access, new_refresh = await auth_service.refresh(uow, refresh_token)
    set_refresh_cookie(response, new_refresh)
    return AccessTokenResponse(access_token=access)


@router.post(
    "/logout",
    status_code=HTTP_204_NO_CONTENT,
    dependencies=[AuthLogoutLimit],
)
async def logout_user(
    response: Response,
    uow: UowDep,
    refresh_token: RefreshTokenCookie = None,
) -> None:
    """Revoke the current refresh session and clear the refresh cookie."""
    if not refresh_token:
        raise InvalidTokenError
    await auth_service.logout(uow, refresh_token)
    clear_refresh_cookie(response)


@router.get(
    "/sessions",
    response_model=list[ClientSessionRead],
    dependencies=[DomainReadLimit],
)
async def list_sessions(
    current_user: CurrentUserDep,
    uow: UowDep,
    device_id: DeviceIdCookie = None,
) -> list[ClientSessionRead]:
    """List sessions for the current user; is_current needs the device cookie."""
    return await auth_service.list_sessions(uow, current_user.id, device_id)


@router.delete(
    "/sessions",
    status_code=HTTP_204_NO_CONTENT,
    dependencies=[AuthLogoutLimit],
)
async def delete_all_sessions(
    uow: UowDep,
    refresh_token: RefreshTokenCookie = None,
) -> None:
    """Revoke all of the user's sessions except the one tied to the refresh cookie."""
    if not refresh_token:
        raise InvalidTokenError
    await auth_service.logout_all_user_sessions(uow, refresh_token)


@router.delete(
    "/sessions/{session_id}",
    status_code=HTTP_204_NO_CONTENT,
    dependencies=[DomainWriteLimit],
)
async def delete_session(
    session_id: UUID,
    response: Response,
    current_user: CurrentUserDep,
    uow: UowDep,
    device_id: DeviceIdCookie = None,
) -> None:
    """Revoke one session by id (Bearer). Clears refresh if it was this device."""
    was_current = await auth_service.delete_session(
        uow, current_user.id, session_id, current_device_id=device_id
    )
    if was_current:
        clear_refresh_cookie(response)


@router.get("/me", response_model=UserRead, dependencies=[DomainReadLimit])
async def get_me(current_user: CurrentUserDep) -> UserRead:
    return current_user
