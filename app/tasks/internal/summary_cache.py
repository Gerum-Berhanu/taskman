"""Task summary cache: key shape and fail-open get/set/delete."""

from typing import Any
from uuid import UUID

from app.core.config import settings
from app.infrastructure.redis.client import redis_clients
from app.infrastructure.redis.errors import REDIS_DATA_ERRORS
from app.observability.events.domain import CACHE_BACKEND_ERROR
from app.observability.log_event import EventLogger


logger = EventLogger(__name__)


def summary_key(workspace_id: UUID) -> str:
    return f"cache:ws:{workspace_id}:tasks:summary"


async def get_cached_summary(workspace_id: UUID) -> dict[str, Any] | None:
    """Return cached summary JSON.

    Redis errors and corrupt JSON are logged and treated as a cache miss (fail-open).

    Returns:
        Parsed JSON, or None on miss or Redis failure.
    """
    key = summary_key(workspace_id)
    try:
        return await redis_clients.cache.get_json(key)
    except REDIS_DATA_ERRORS:
        logger.error(
            CACHE_BACKEND_ERROR,
            exc_info=True,
            op="get",
            key=key,
        )
        return None


async def set_cached_summary(workspace_id: UUID, payload: dict[str, Any]) -> None:
    """Store summary JSON; log and no-op on Redis failure (fail-open)."""
    key = summary_key(workspace_id)
    try:
        await redis_clients.cache.set_json(
            key,
            payload,
            ttl_seconds=settings.task_summary_cache_ttl_seconds,
        )
    except REDIS_DATA_ERRORS:
        logger.error(
            CACHE_BACKEND_ERROR,
            exc_info=True,
            op="set",
            key=key,
        )


async def invalidate_summary_cache(workspace_id: UUID) -> None:
    """Delete the summary cache key; log and no-op on Redis failure (fail-open).

    Typical callers invalidate before commit. A concurrent summary() can repopulate
    pre-commit data until TTL, and a failed delete leaves the old entry until TTL.
    """
    key = summary_key(workspace_id)
    try:
        await redis_clients.cache.delete_keys(key)
    except REDIS_DATA_ERRORS:
        logger.error(
            CACHE_BACKEND_ERROR,
            exc_info=True,
            op="delete",
            key=key,
            workspace_id=workspace_id,
        )
