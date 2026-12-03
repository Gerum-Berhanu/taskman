"""Task export job."""

import asyncio
import csv
import io
import logging
from collections.abc import Callable, Coroutine, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from uuid import UUID

from sqlmodel import col, select

from app.infrastructure.database.unit_of_work import unit_of_work
from app.infrastructure.email.mails import send_tasks_export_email
from app.infrastructure.messaging.celery_app import celery_app
from app.observability.events.ops import TASK_EXPORT_FAILED, TASK_EXPORT_SENT
from app.observability.log_event import log_event
from app.tasks.models import Task


logger = logging.getLogger(__name__)
CSV_COLUMNS = (
    "id",
    "title",
    "description",
    "status",
    "due_date",
    "assigned_user_id",
    "created_at",
    "updated_at",
)


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def tasks_to_csv(rows: Sequence[Task]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, extrasaction="ignore")
    writer.writeheader()
    for row in rows:
        data = row.model_dump()
        writer.writerow({column: _cell(data.get(column)) for column in CSV_COLUMNS})
    return buf.getvalue()


async def run_tasks_export(
    *,
    workspace_id: UUID,
    to_email: str,
    actor_id: str | None = None,
) -> None:
    try:
        async with unit_of_work() as uow:
            result = await uow.session.exec(
                select(Task)
                .where(Task.workspace_id == workspace_id)
                .order_by(col(Task.created_at), col(Task.title), col(Task.id))
            )
            rows = list(result.all())
        csv_text = tasks_to_csv(rows)
        subject = await asyncio.to_thread(
            send_tasks_export_email,
            to=to_email,
            workspace_id=str(workspace_id),
            csv_text=csv_text,
        )
    except Exception:
        log_event(
            logger,
            logging.ERROR,
            TASK_EXPORT_FAILED,
            exc_info=True,
            workspace_id=workspace_id,
            email=to_email,
            actor_id=actor_id or "-",
        )
        return
    log_event(
        logger,
        logging.INFO,
        TASK_EXPORT_SENT,
        workspace_id=workspace_id,
        email=to_email,
        actor_id=actor_id or "-",
        subject=subject,
    )


def _run_async(factory: Callable[[], Coroutine[Any, Any, None]]) -> None:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        asyncio.run(factory())
        return
    with ThreadPoolExecutor(max_workers=1) as executor:
        executor.submit(lambda: asyncio.run(factory())).result()


@celery_app.task(name="taskman.export_workspace_tasks")
def export_workspace_tasks(
    workspace_id: str, to_email: str, actor_id: str | None = None
) -> None:
    _run_async(
        lambda: run_tasks_export(
            workspace_id=UUID(workspace_id),
            to_email=to_email,
            actor_id=actor_id,
        )
    )
