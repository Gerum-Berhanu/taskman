"""Task export job."""

import asyncio
import csv
import io
from collections.abc import Callable, Coroutine, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from uuid import UUID

from sqlmodel import col, select

from app.infrastructure.database.unit_of_work import unit_of_work
from app.infrastructure.email.mails import send_tasks_export_email
from app.infrastructure.messaging.celery_app import celery_app
from app.observability.events.ops import TASK_EXPORT_FAILED, TASK_EXPORT_SENT
from app.observability.log_event import EventLogger
from app.tasks.models import Task


logger = EventLogger(__name__)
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
    """Build the workspace task CSV and email it to to_email.

    Any exception is logged as TASK_EXPORT_FAILED and swallowed. TASK_EXPORT_SENT
    means send_tasks_export_email returned, not that mail was delivered, because
    send_mail may skip sending or swallow transport errors.

    Args:
        actor_id: User who requested the export. Used only for log fields.
    """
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
        logger.error(
            TASK_EXPORT_FAILED,
            exc_info=True,
            workspace_id=workspace_id,
            email=to_email,
            actor_id=actor_id or "-",
        )
        return
    logger.info(
        TASK_EXPORT_SENT,
        workspace_id=workspace_id,
        email=to_email,
        actor_id=actor_id or "-",
        subject=subject,
    )


def _run_async(factory: Callable[[], Coroutine[Any, Any, None]]) -> None:
    """Run the coroutine to completion, in a helper thread when an event loop is already running."""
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
