import asyncio
import logging
import sys

from app.observability.events.ops import (
    CLIENT_SESSIONS_PURGE_FAILED,
    CLIENT_SESSIONS_PURGED,
)
from app.observability.log_event import log_event
from app.observability.setup import setup_logging
from app.infrastructure.database.unit_of_work import unit_of_work


logger = logging.getLogger(__name__)


async def run_purge_expired_sessions() -> None:
    try:
        async with unit_of_work() as uow:
            count = await uow.client_sessions.delete_expired()
    except Exception:
        log_event(
            logger,
            logging.ERROR,
            CLIENT_SESSIONS_PURGE_FAILED,
            exc_info=True,
        )
        raise

    log_event(
        logger,
        logging.INFO,
        CLIENT_SESSIONS_PURGED,
        deleted=count,
    )


if __name__ == "__main__":
    try:
        setup_logging()
        asyncio.run(run_purge_expired_sessions())
    except Exception:
        sys.exit(1)
    