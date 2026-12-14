"""Pending registration tickets stored in Redis with a TTL."""

from typing import TypedDict
from uuid import UUID, uuid4

from app.core.config import settings
from app.infrastructure.redis.client import redis_clients


class PendingData(TypedDict):
    email: str
    hashed_password: str
    otp_hash: str
    attempts: int


def pending_key(registration_id: UUID) -> str:
    return f"register:pending:{registration_id}"


async def create_pending(*, email: str, hashed_password: str, otp_hash: str) -> UUID:
    """Store a pending registration and return its opaque id.

    Raises:
        RedisError: Propagates so callers can fail closed.
    """
    opaque_id = uuid4()
    key = pending_key(opaque_id)
    value = {
        "email": email,
        "hashed_password": hashed_password,
        "otp_hash": otp_hash,
        "attempts": "0",
    }
    await redis_clients.registration.set_hash(
        key,
        value,
        ttl_seconds=settings.registration_otp_ttl_seconds,
    )
    return opaque_id


async def get_pending(registration_id: UUID) -> PendingData | None:
    data = await redis_clients.registration.get_hash(pending_key(registration_id))
    if data is None:
        return None
    return {
        "email": data["email"],
        "hashed_password": data["hashed_password"],
        "otp_hash": data["otp_hash"],
        "attempts": int(data["attempts"]),
    }


async def clear_pending(registration_id: UUID) -> None:
    await redis_clients.registration.delete_keys(pending_key(registration_id))


async def incr_attempt(registration_id: UUID) -> int | None:
    """Increment the attempt counter on a pending ticket.

    The exists check and hincrby are separate calls, so a ticket that expires in
    between is recreated by hincrby without a TTL.

    Returns:
        The new attempt count, or None when the ticket was already gone.
    """
    key = pending_key(registration_id)
    if not await redis_clients.registration.key_exists(key):
        return None
    return await redis_clients.registration.hincrby(key, "attempts", 1)
