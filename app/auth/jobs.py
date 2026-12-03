"""Expired client session purge job."""

import asyncio
import logging
import sys
from collections.abc import Callable, Coroutine
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from sqlmodel import col, delete

from app.auth.models import ClientSession
from app.core.timeutils import utcnow
from app.infrastructure.database.unit_of_work import unit_of_work
from app.infrastructure.messaging.celery_app import celery_app
from app.observability.events.ops import (
    CLIENT_SESSIONS_PURGE_FAILED,
    CLIENT_SESSIONS_PURGED,
)
from app.observability.log_event import log_event
from app.observability.setup import setup_logging


logger = logging.getLogger(__name__)


def _run_async(factory: Callable[[], Coroutine[Any, Any, None]]) -> None:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(factory())
        return
    with ThreadPoolExecutor(max_workers=1) as executor:
        executor.submit(lambda: asyncio.run(factory())).result()


async def run_purge_expired_sessions() -> None:
    try:
        async with unit_of_work() as uow:
            result = await uow.session.exec(
                delete(ClientSession).where(
                    col(ClientSession.expires_at) <= utcnow()
                )
            )
            count = result.rowcount or 0
    except Exception:
        log_event(
            logger,
            logging.ERROR,
            CLIENT_SESSIONS_PURGE_FAILED,
            exc_info=True,
        )
        raise
    log_event(logger, logging.INFO, CLIENT_SESSIONS_PURGED, deleted=count)


@celery_app.task(name="taskman.purge_expired_client_sessions")
def purge_expired_sessions_task() -> None:
    _run_async(run_purge_expired_sessions)


if __name__ == "__main__":
    try:
        setup_logging()
        asyncio.run(run_purge_expired_sessions())
    except Exception:
        sys.exit(1)
