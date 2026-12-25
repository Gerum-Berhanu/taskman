"""Authentication, token issuance, and session lifecycle."""

from datetime import timedelta
from typing import Any
from uuid import UUID

import jwt
from pydantic import EmailStr
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlmodel import col, delete, select

from app.auth.exceptions import (
    InvalidCredentialsError,
    InvalidTokenError,
    LoginConflictError,
    SessionNotFoundError,
)
from app.auth.internal.refresh_tokens import generate_refresh_token, hash_refresh_token
from app.auth.models import ClientSession, RefreshToken
from app.auth.schemas import ClientSessionRead
from app.core.config import settings
from app.core.timeutils import ensure_utc, utcnow
from app.infrastructure.database.unit_of_work import UnitOfWork
from app.observability.events.domain import (
    USER_LOGIN_SUCCEEDED,
    USER_LOGOUT,
    USER_LOGOUT_ALL,
)
from app.observability.log_event import EventLogger
from app.users import service as users_service
from app.users.internal.passwords import get_password_hash, verify_password
from app.users.schemas import UserRead

logger = EventLogger(__name__)
# Dummy hash so missing-user login still runs verify_password (uniform timing).
_DUMMY_HASH = get_password_hash("__timing_guard__")


def _clip(value: str | None, max_len: int) -> str | None:
    if value is None or not value.strip():
        return None
    return value[:max_len]


async def _authenticate(uow: UnitOfWork, email: EmailStr, password: str):
    user = await users_service.get_by_email(uow, email)
    if not user:
        verify_password(password, _DUMMY_HASH)
        raise InvalidCredentialsError
    if not verify_password(password, user.hashed_password) or not user.is_active:
        raise InvalidCredentialsError
    return user


async def _make_room(uow: UnitOfWork, user_id: UUID) -> None:
    """Evict the least recently active sessions so one more fits under the per-user cap."""
    keep = settings.max_client_sessions_per_user - 1
    activity = func.coalesce(ClientSession.rotated_at, ClientSession.created_at)
    result = await uow.session.exec(
        select(ClientSession)
        .where(col(ClientSession.user_id) == user_id)
        .order_by(activity.asc(), col(ClientSession.id).asc())
    )
    rows = result.all()
    for row in rows[: max(0, len(rows) - keep)]:
        await uow.session.delete(row)
    if len(rows) > keep:
        await uow.session.flush()


async def login(
    uow: UnitOfWork,
    email: EmailStr,
    password: str,
    device_id: UUID | None = None,
    *,
    user_agent: str | None = None,
    ip_address: str | None = None,
) -> tuple[str, str, UUID]:
    """Authenticate and open a client session.

    When device_id is given, any existing session with that device id is deleted
    first, whichever user owns it. The user's oldest sessions are then evicted by
    least recent activity (rotated_at, else created_at) to stay within
    MAX_CLIENT_SESSIONS_PER_USER.

    Args:
        device_id: Device cookie to reuse. A new device id is generated when None.

    Returns:
        (access_token, raw_refresh_token, device_id).
    """
    user = await _authenticate(uow, email, password)

    client_session = ClientSession(
        user_id=user.id,
        user_agent=_clip(user_agent, 512),
        ip_address=_clip(ip_address, 45),
    )

    if device_id is not None:
        await uow.session.exec(
            delete(ClientSession).where(col(ClientSession.device_id) == device_id)
        )
        client_session.device_id = device_id
    await _make_room(uow, user.id)

    uow.session.add(client_session)
    try:
        await uow.session.flush()
    except IntegrityError:
        raise LoginConflictError from None

    raw_token = generate_refresh_token()
    refresh_token = RefreshToken(
        client_session_id=client_session.id,
        token_hash=hash_refresh_token(raw_token),
    )
    uow.session.add(refresh_token)
    await uow.session.flush()
    client_session.active_token_id = refresh_token.id
    await uow.session.flush()

    logger.info(
        USER_LOGIN_SUCCEEDED,
        after_commit=uow,
        user_id=user.id,
    )
    return (
        _create_access_token({"sub": str(user.id)}),
        raw_token,
        client_session.device_id,
    )


async def list_sessions(
    uow: UnitOfWork, user_id: UUID, current_device_id: UUID | None
) -> list[ClientSessionRead]:
    result = await uow.session.exec(
        select(ClientSession)
        .where(col(ClientSession.user_id) == user_id)
        .order_by(
            col(ClientSession.created_at).desc(),
            col(ClientSession.rotated_at).desc(),
            col(ClientSession.id),
        )
    )
    return [
        ClientSessionRead.model_validate(
            {
                **session.model_dump(),
                "is_current": current_device_id == session.device_id,
            }
        )
        for session in result.all()
    ]


async def delete_session(
    uow: UnitOfWork,
    user_id: UUID,
    session_id: UUID,
    *,
    current_device_id: UUID | None = None,
) -> bool:
    """Delete one of the user's sessions.

    Returns:
        True when the deleted session belongs to current_device_id.
    """
    session = await uow.session.get(ClientSession, session_id)
    if session is None or session.user_id != user_id:
        raise SessionNotFoundError
    was_current = (
        current_device_id is not None and session.device_id == current_device_id
    )
    result = await uow.session.exec(
        delete(ClientSession).where(col(ClientSession.id) == session_id)
    )
    if not result.rowcount:
        raise SessionNotFoundError
    logger.info(
        USER_LOGOUT,
        after_commit=uow,
        user_id=user_id,
        session_id=session_id,
    )
    return was_current


async def _get_token_and_session(
    uow: UnitOfWork, token: str
) -> tuple[RefreshToken, ClientSession]:
    result = await uow.session.exec(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(token))
    )
    token_row = result.first()
    if token_row is None:
        raise InvalidTokenError
    session = await uow.session.get(ClientSession, token_row.client_session_id)
    if session is None:
        raise InvalidTokenError
    return token_row, session


async def _delete_and_reject(uow: UnitOfWork, session_id: UUID) -> None:
    """Delete the session and commit, then fail auth.

    Commits before failing so the deletion is not rolled back with the request error.
    """
    await uow.session.exec(
        delete(ClientSession).where(col(ClientSession.id) == session_id)
    )
    await uow.commit()
    raise InvalidTokenError


async def _require_active_refresh(uow: UnitOfWork, token: str) -> ClientSession:
    row, session = await _get_token_and_session(uow, token)
    if row.id != session.active_token_id:
        await _delete_and_reject(uow, session.id)
    if ensure_utc(session.expires_at) <= utcnow():
        await _delete_and_reject(uow, session.id)
    user = await users_service.get(uow, session.user_id)
    if user is None or not user.is_active:
        await _delete_and_reject(uow, session.id)
    return session


async def refresh(uow: UnitOfWork, token: str) -> tuple[str, str]:
    """Rotate the refresh token and extend the session expiry.

    A reused or expired token, or a missing or inactive user, deletes the session
    before failing auth.

    Returns:
        (access_token, new_raw_refresh_token).
    """
    session = await _require_active_refresh(uow, token)
    raw_token = generate_refresh_token()
    token_row = RefreshToken(
        client_session_id=session.id,
        token_hash=hash_refresh_token(raw_token),
    )
    uow.session.add(token_row)
    await uow.session.flush()
    session.active_token_id = token_row.id
    session.rotated_at = utcnow()
    session.expires_at = utcnow() + timedelta(
        minutes=settings.refresh_token_expire_minutes
    )
    await uow.session.flush()
    return _create_access_token({"sub": str(session.user_id)}), raw_token


async def logout(uow: UnitOfWork, token: str) -> None:
    """Delete the session that owns the refresh token.

    A reused token still deletes the session, then fails auth.
    """
    token_row, session = await _get_token_and_session(uow, token)
    if token_row.id != session.active_token_id:
        await _delete_and_reject(uow, session.id)
    await uow.session.exec(
        delete(ClientSession).where(col(ClientSession.id) == session.id)
    )
    logger.info(
        USER_LOGOUT,
        after_commit=uow,
        user_id=session.user_id,
        session_id=session.id,
    )


async def logout_all_user_sessions(uow: UnitOfWork, token: str) -> None:
    """Delete all of the token owner's sessions except the one presented.

    A reused or expired token deletes only its own session, then fails auth.
    """
    token_row, session = await _get_token_and_session(uow, token)
    if token_row.id != session.active_token_id:
        await _delete_and_reject(uow, session.id)
    if ensure_utc(session.expires_at) <= utcnow():
        await _delete_and_reject(uow, session.id)
    await uow.session.exec(
        delete(ClientSession).where(
            col(ClientSession.user_id) == session.user_id,
            col(ClientSession.id) != session.id,
        )
    )
    logger.info(
        USER_LOGOUT_ALL,
        after_commit=uow,
        user_id=session.user_id,
        session_id=session.id,
    )


def _create_access_token(
    data: dict[str, Any], expires_delta: timedelta | None = None
) -> str:
    payload = data.copy()
    payload["exp"] = utcnow() + (
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.access_token_expire_minutes)
    )
    return jwt.encode(
        payload=payload, key=settings.secret_key, algorithm=settings.algorithm
    )


def _get_id_from_token(token: str) -> UUID:
    try:
        payload = jwt.decode(
            token, settings.secret_key, algorithms=[settings.algorithm]
        )
        sub = payload.get("sub")
        if not isinstance(sub, str):
            raise InvalidTokenError
        return UUID(sub)
    except (jwt.PyJWTError, ValueError):
        raise InvalidTokenError from None


async def get_user_from_token(uow: UnitOfWork, token: str) -> UserRead:
    """Return the user for an access token. A missing or inactive user fails as an invalid token."""
    user = await users_service.get(uow, _get_id_from_token(token))
    if user is None or not user.is_active:
        raise InvalidTokenError
    return UserRead.model_validate(user, from_attributes=True)
