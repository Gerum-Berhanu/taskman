"""Unit of Work: one transaction boundary plus after-commit callbacks."""

from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager

from sqlmodel.ext.asyncio.session import AsyncSession

from app.infrastructure.database.session import async_session_factory
from app.observability.events.ops import AFTER_COMMIT_FAILED
from app.observability.log_event import EventLogger


logger = EventLogger(__name__)


@asynccontextmanager
async def unit_of_work() -> AsyncIterator["UnitOfWork"]:
    """Open a session and UnitOfWork for jobs outside FastAPI Depends.

    Commits on clean exit; rolls back when the block raises.
    """
    async with async_session_factory() as session:
        async with UnitOfWork(session) as uow:
            yield uow


class UnitOfWork:
    """One DB transaction with after-commit hooks; commits on clean exit, rolls back on error."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self._after_commit: list[Callable[[], None]] = []

    def after_commit(self, callback: Callable[[], None]) -> None:
        """Queue a callback to run after a successful commit."""
        self._after_commit.append(callback)

    async def commit(self) -> None:
        """Commit the session, then run queued after-commit callbacks."""
        try:
            await self.session.commit()
        except Exception:
            # No callback should run when the database commit fails.
            self._after_commit.clear()
            raise

        # Detach first so a later commit on this unit of work cannot run them again.
        callbacks = self._after_commit
        self._after_commit = []

        for callback in callbacks:
            try:
                callback()
            except Exception:
                # The commit already succeeded; a failing callback must not
                # turn it into a failed request.
                logger.error(AFTER_COMMIT_FAILED, exc_info=True)

    async def rollback(self) -> None:
        """Roll back the session and discard pending after-commit callbacks."""
        try:
            await self.session.rollback()
        finally:
            # Callbacks belong to the rolled-back work, so they must not run.
            self._after_commit.clear()

    async def __aenter__(self) -> "UnitOfWork":
        return self

    async def __aexit__(self, exc_type, exc, tb) -> None:
        if exc_type is None:
            await self.commit()
        else:
            await self.rollback()
