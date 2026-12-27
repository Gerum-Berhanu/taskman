"""User queries and registration use cases."""

from collections.abc import Collection
from uuid import UUID

from celery.exceptions import OperationalError
from sqlalchemy.exc import IntegrityError
from sqlmodel import col, select

from app.auth.schemas import RegisterVerify
from app.core.config import settings
from app.exceptions import ServiceUnavailableError
from app.infrastructure.database.unit_of_work import UnitOfWork
from app.infrastructure.redis.errors import REDIS_DATA_ERRORS
from app.observability.events.domain import USER_REGISTERED
from app.observability.log_event import EventLogger
from app.users.exceptions import (
    EmailAlreadyRegisteredError,
    InvalidEmailDomainError,
    RegistrationOtpAttemptsExceededError,
    RegistrationOtpInvalidError,
)
from app.users.internal.email_domains import is_email_domain_allowed
from app.users.internal.passwords import get_password_hash, verify_password
from app.users.internal.pending import (
    clear_pending,
    create_pending,
    get_pending,
    incr_attempt,
)
from app.users.internal.registration_otp import (
    generate_registration_otp,
    hash_registration_otp,
    verify_registration_otp,
)
from app.users.jobs import (
    send_registration_otp_email_task,
    send_welcome_email_task,
)
from app.users.models import User
from app.users.schemas import UserCreate, UserRead

logger = EventLogger(__name__)
# Dummy hash so missing-user login still runs verify_password (uniform timing).
_DUMMY_HASH = get_password_hash("__timing_guard__")


async def get(uow: UnitOfWork, user_id: UUID) -> User | None:
    return await uow.session.get(User, user_id)


async def list_by_ids(uow: UnitOfWork, user_ids: Collection[UUID]) -> list[User]:
    if not user_ids:
        return []
    result = await uow.session.exec(select(User).where(col(User.id).in_(user_ids)))
    return list(result.all())


async def get_by_email(uow: UnitOfWork, email: str) -> User | None:
    result = await uow.session.exec(select(User).where(User.email == email))
    return result.first()


async def verify_credentials(uow: UnitOfWork, email: str, password: str) -> User | None:
    """Return the user when email and password match, else None."""
    user = await get_by_email(uow, email)
    if not user:
        verify_password(password, _DUMMY_HASH)
        return None
    if not verify_password(password, user.hashed_password):
        return None
    return user


async def set_is_active(
    uow: UnitOfWork, user_id: UUID, *, is_active: bool
) -> User | None:
    """Set is_active and return the user, or None when the user does not exist."""
    user = await get(uow, user_id)
    if user is None:
        return None
    user.is_active = is_active
    await uow.session.flush()
    await uow.session.refresh(user)
    return user


def _assert_email_domain_allowed(email: str) -> None:
    if not is_email_domain_allowed(email):
        raise InvalidEmailDomainError


async def start_registration(uow: UnitOfWork, payload: UserCreate) -> UUID:
    """Store a pending registration and queue the OTP email.

    Returns:
        The registration id to pass to complete_registration.
    """
    email = payload.email
    _assert_email_domain_allowed(email)
    if await get_by_email(uow, email) is not None:
        raise EmailAlreadyRegisteredError

    plain_otp = generate_registration_otp()
    try:
        registration_id = await create_pending(
            email=email,
            hashed_password=get_password_hash(payload.password),
            otp_hash=hash_registration_otp(plain_otp),
        )
    except REDIS_DATA_ERRORS:
        raise ServiceUnavailableError from None

    try:
        send_registration_otp_email_task.delay(email, plain_otp)
    except OperationalError:
        raise ServiceUnavailableError from None
    return registration_id


async def _verify_registration(
    payload: RegisterVerify,
) -> tuple[str, str, UUID]:
    """Validate the OTP against the pending ticket.

    A wrong OTP increments the attempt counter. Exhausted attempts clear the ticket.

    Returns:
        (email, hashed_password, registration_id) from the ticket.
    """
    registration_id = payload.registration_id
    try:
        pending = await get_pending(registration_id)
        if not pending:
            raise RegistrationOtpInvalidError
        if pending["attempts"] >= settings.registration_otp_max_attempts:
            await clear_pending(registration_id)
            raise RegistrationOtpAttemptsExceededError
        if not verify_registration_otp(payload.otp, pending["otp_hash"]):
            await incr_attempt(registration_id)
            raise RegistrationOtpInvalidError
        return pending["email"], pending["hashed_password"], registration_id
    except REDIS_DATA_ERRORS:
        raise ServiceUnavailableError from None


async def complete_registration(uow: UnitOfWork, payload: RegisterVerify) -> UserRead:
    """Create the user from a verified pending ticket.

    Clears the Redis ticket after a successful flush (and on IntegrityError), before
    the request UoW commits. Logs registration and queues the welcome email after commit.
    """
    email, hashed_password, registration_id = await _verify_registration(payload)
    try:
        user = User(email=email, hashed_password=hashed_password)
        uow.session.add(user)
        await uow.session.flush()
        await uow.session.refresh(user)
    except IntegrityError:
        await clear_pending(registration_id)
        raise EmailAlreadyRegisteredError from None

    try:
        await clear_pending(registration_id)
    except REDIS_DATA_ERRORS:
        raise ServiceUnavailableError from None

    logger.info(
        USER_REGISTERED,
        after_commit=uow,
        user_id=user.id,
        email=user.email,
    )
    uow.after_commit(lambda: send_welcome_email_task.delay(user.email))
    return UserRead.model_validate(user, from_attributes=True)
