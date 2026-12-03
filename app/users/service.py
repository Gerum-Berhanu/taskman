"""User queries and registration use cases."""

from logging import INFO, getLogger
from uuid import UUID

from celery.exceptions import OperationalError
from sqlalchemy.exc import IntegrityError
from sqlmodel import select

from app.core.config import settings
from app.dto.api.auth import RegisterVerify, UserCreateResponse
from app.infrastructure.database.unit_of_work import UnitOfWork
from app.infrastructure.redis.errors import REDIS_DATA_ERRORS
from app.observability.events.domain import USER_REGISTERED
from app.observability.log_event import log_event
from app.users.exceptions import (
    EmailAlreadyRegisteredError,
    InvalidEmailDomainError,
    RegistrationOtpAttemptsExceededError,
    RegistrationOtpInvalidError,
)
from app.users.jobs import (
    send_registration_otp_email_task,
    send_welcome_email_task,
)
from app.users.models import User
from app.users.pending import clear_pending, create_pending, get_pending, incr_attempt
from app.users.schemas import UserCreate
from app.users.utils import (
    generate_registration_otp,
    get_password_hash,
    hash_registration_otp,
    verify_registration_otp,
)
from app.exceptions import ServiceUnavailableError


logger = getLogger(__name__)


async def get(uow: UnitOfWork, user_id: UUID) -> User | None:
    return await uow.session.get(User, user_id)


async def get_by_email(uow: UnitOfWork, email: str) -> User | None:
    result = await uow.session.exec(select(User).where(User.email == email))
    return result.first()


async def set_is_active(
    uow: UnitOfWork, user_id: UUID, *, is_active: bool
) -> User | None:
    user = await get(uow, user_id)
    if user is None:
        return None
    user.is_active = is_active
    await uow.session.flush()
    await uow.session.refresh(user)
    return user


def _assert_email_domain_allowed(email: str) -> None:
    allowed = settings.allowed_email_domains
    if allowed and email.rsplit("@", 1)[-1].casefold() not in allowed:
        raise InvalidEmailDomainError


async def start_registration(uow: UnitOfWork, payload: UserCreate) -> UUID:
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


async def complete_registration(
    uow: UnitOfWork, payload: RegisterVerify
) -> UserCreateResponse:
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

    log_event(
        logger,
        INFO,
        USER_REGISTERED,
        after_commit=uow,
        user_id=user.id,
        email=user.email,
    )
    uow.after_commit(lambda: send_welcome_email_task.delay(user.email))
    return UserCreateResponse(id=user.id, email=user.email)
