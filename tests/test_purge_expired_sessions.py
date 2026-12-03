"""Purge expired client sessions (repo delete + CASCADE)."""

import asyncio
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlmodel import col, delete, select

from app.core.config import settings
from app.core.timeutils import utcnow
from app.auth.jobs import purge_expired_sessions_task
from app.auth.models import ClientSession, RefreshToken
from app.main import app
from app.infrastructure.database.unit_of_work import UnitOfWork
from app.infrastructure.messaging.celery_app import celery_app
from app.users.models import User


async def _seed_expired_and_live() -> tuple[object, object, object, object]:
    """Create one expired and one live session (each with a refresh token)."""
    session_factory = app.state.test_session_factory
    async with session_factory() as session:
        async with UnitOfWork(session) as uow:
            user = User(email="purge@example.com", hashed_password="not-used")
            session.add(user)
            await session.flush()
            await session.refresh(user)
            expired = ClientSession(user_id=user.id)
            live = ClientSession(user_id=user.id)
            session.add(expired)
            session.add(live)
            await session.flush()

            expired_token = RefreshToken(
                client_session_id=expired.id,
                token_hash=f"expired-{uuid4()}",
            )
            live_token = RefreshToken(
                client_session_id=live.id,
                token_hash=f"live-{uuid4()}",
            )
            session.add(expired_token)
            session.add(live_token)
            await session.flush()
            expired.active_token_id = expired_token.id
            live.active_token_id = live_token.id
            await session.flush()

            orm_expired = await session.get(ClientSession, expired.id)
            assert orm_expired is not None
            orm_expired.expires_at = utcnow() - timedelta(seconds=1)
            session.add(orm_expired)
            await session.flush()

            return expired.id, expired_token.id, live.id, live_token.id


async def _purge_expired() -> int:
    session_factory = app.state.test_session_factory
    async with session_factory() as session:
        async with UnitOfWork(session) as uow:
            result = await session.exec(
                delete(ClientSession).where(
                    col(ClientSession.expires_at) <= utcnow()
                )
            )
            return result.rowcount or 0


async def _exists(model: type, identity: object) -> bool:
    session_factory = app.state.test_session_factory
    async with session_factory() as session:
        return await session.get(model, identity) is not None


async def _refresh_token_count_for_session(session_id: object) -> int:
    session_factory = app.state.test_session_factory
    async with session_factory() as session:
        result = await session.exec(
            select(RefreshToken).where(RefreshToken.client_session_id == session_id)
        )
        return len(result.all())


def test_delete_expired_removes_expired_session_and_tokens_keeps_live(
    client: TestClient,
) -> None:
    """When the purge query deletes expired client sessions.
    Then it removes the expired session and cascaded token while preserving the live pair."""
    expired_session_id, expired_token_id, live_session_id, live_token_id = asyncio.run(
        _seed_expired_and_live()
    )

    deleted = asyncio.run(_purge_expired())
    assert deleted == 1

    assert asyncio.run(_exists(ClientSession, expired_session_id)) is False
    assert asyncio.run(_exists(RefreshToken, expired_token_id)) is False
    assert asyncio.run(_refresh_token_count_for_session(expired_session_id)) == 0

    assert asyncio.run(_exists(ClientSession, live_session_id)) is True
    assert asyncio.run(_exists(RefreshToken, live_token_id)) is True


def test_beat_schedule_registers_session_purge() -> None:
    """When the Celery beat schedule is inspected.
    Then it registers taskman.purge_expired_client_sessions at the configured interval."""
    entry = celery_app.conf.beat_schedule["purge-expired-client-sessions"]
    assert entry["task"] == "taskman.purge_expired_client_sessions"
    assert entry["schedule"] == float(settings.session_purge_interval_seconds)


def test_purge_celery_task_invokes_job(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When purge_expired_sessions_task.delay() runs.
    Then it invokes run_purge_expired_sessions() once."""
    called: list[bool] = []

    async def fake() -> None:
        called.append(True)

    monkeypatch.setattr(
        "app.auth.jobs.run_purge_expired_sessions",
        fake,
    )
    purge_expired_sessions_task.delay()
    assert called == [True]