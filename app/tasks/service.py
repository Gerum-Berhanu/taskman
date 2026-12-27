"""Workspace-scoped task use cases and queries."""

from typing import cast
from uuid import UUID

from celery.exceptions import OperationalError
from pydantic import ValidationError
from sqlmodel import col, func, insert, select
from sqlmodel import delete as sql_delete

from app.core.request_context import current_user_id_ctx
from app.core.timeutils import utcnow
from app.exceptions import ServiceUnavailableError
from app.infrastructure.database.unit_of_work import UnitOfWork
from app.observability.events.domain import (
    CACHE_BACKEND_ERROR,
    TASK_UPDATED,
    TASKS_CREATED,
    TASKS_DELETED,
)
from app.observability.log_event import EventLogger
from app.tasks.exceptions import AssigneeNotInWorkspaceError, TaskNotFoundError
from app.tasks.internal.summary_cache import (
    get_cached_summary,
    invalidate_summary_cache,
    set_cached_summary,
)
from app.tasks.jobs import export_workspace_tasks
from app.tasks.models import Task
from app.tasks.schemas import TaskCreate, TaskRead, TaskSummaryRead, TaskUpdate
from app.workspace_members import service as members_service

logger = EventLogger(__name__)


def _to_read(task: Task) -> TaskRead:
    return TaskRead.model_validate(task, from_attributes=True)


async def _assert_assignees_in_workspace(
    uow: UnitOfWork, workspace_id: UUID, user_ids: set[UUID]
) -> None:
    if not user_ids:
        return
    found = await members_service.list_in_workspace(uow, workspace_id, user_ids)
    if {member.user_id for member in found} != user_ids:
        raise AssigneeNotInWorkspaceError


async def create(
    uow: UnitOfWork, payload: list[TaskCreate], workspace_id: UUID
) -> list[TaskRead]:
    user_ids = {
        item.assigned_user_id for item in payload if item.assigned_user_id is not None
    }
    await _assert_assignees_in_workspace(uow, workspace_id, user_ids)
    rows = [{**item.model_dump(), "workspace_id": workspace_id} for item in payload]
    result = await uow.session.exec(insert(Task).values(rows).returning(Task))
    tasks = cast(list[Task], list(result.scalars().all()))
    logger.info(
        TASKS_CREATED,
        after_commit=uow,
        count=len(tasks),
        workspace_id=workspace_id,
        actor_id=current_user_id_ctx.get(),
    )
    await invalidate_summary_cache(workspace_id)
    return [_to_read(task) for task in tasks]


async def _get_orm(uow: UnitOfWork, workspace_id: UUID, task_id: UUID) -> Task | None:
    result = await uow.session.exec(
        select(Task).where(
            Task.id == task_id,
            Task.workspace_id == workspace_id,
        )
    )
    return result.first()


async def get(uow: UnitOfWork, workspace_id: UUID, task_id: UUID) -> TaskRead:
    task = await _get_orm(uow, workspace_id, task_id)
    if task is None:
        raise TaskNotFoundError
    return _to_read(task)


async def list_all(uow: UnitOfWork, workspace_id: UUID) -> list[TaskRead]:
    activity = func.coalesce(Task.updated_at, Task.created_at)
    # coalesce so None values are jumped
    result = await uow.session.exec(
        select(Task)
        .where(Task.workspace_id == workspace_id)
        .order_by(
            activity.desc(),
            col(Task.created_at).desc(),
            col(Task.title),
            col(Task.id).desc(),
        )
    )
    return [_to_read(task) for task in result.all()]


async def update(
    uow: UnitOfWork,
    workspace_id: UUID,
    task_id: UUID,
    payload: TaskUpdate,
) -> TaskRead:
    task = await _get_orm(uow, workspace_id, task_id)
    if task is None:
        raise TaskNotFoundError
    updates = payload.model_dump(exclude_unset=True)
    if "assigned_user_id" in updates:
        assignee = updates["assigned_user_id"]
        await _assert_assignees_in_workspace(
            uow, workspace_id, {assignee} if assignee is not None else set()
        )
    for key, value in updates.items():
        setattr(task, key, value)
    if updates:
        task.updated_at = utcnow()
        await uow.session.flush()
        await uow.session.refresh(task)
    logger.info(
        TASK_UPDATED,
        after_commit=uow,
        workspace_id=workspace_id,
        task_id=task_id,
        actor_id=current_user_id_ctx.get(),
    )
    await invalidate_summary_cache(workspace_id)
    return _to_read(task)


async def delete(uow: UnitOfWork, workspace_id: UUID, task_ids: list[UUID]) -> None:
    """Delete the given tasks in the workspace. Unknown ids and ids from other workspaces are ignored."""
    requested = set(task_ids)
    deleted = 0
    if requested:
        result = await uow.session.exec(
            sql_delete(Task).where(
                col(Task.workspace_id) == workspace_id,
                col(Task.id).in_(requested),
            )
        )
        deleted = result.rowcount or 0
    logger.info(
        TASKS_DELETED,
        after_commit=uow,
        count=deleted,
        requested=len(requested),
        workspace_id=workspace_id,
        actor_id=current_user_id_ctx.get(),
    )
    await invalidate_summary_cache(workspace_id)


async def summary(uow: UnitOfWork, workspace_id: UUID) -> TaskSummaryRead:
    """Return per-status task counts, served from cache when present.

    A cache miss, cache failure, or invalid cached payload falls back to the
    database, and the fresh counts are written back to the cache.
    """
    cached = await get_cached_summary(workspace_id)
    if cached is not None:
        try:
            return TaskSummaryRead.model_validate(cached)
        except ValidationError:
            logger.error(
                CACHE_BACKEND_ERROR,
                exc_info=True,
                op="get",
                key="invalid_cached_summary",
                workspace_id=workspace_id,
            )
    result = await uow.session.exec(
        select(Task.status, func.count())
        .where(Task.workspace_id == workspace_id)
        .group_by(col(Task.status))
    )
    counts = {status: 0 for status in ("pending", "in_progress", "completed")}
    for status, count in result.all():
        if status in counts:
            counts[status] = int(count)
    value = TaskSummaryRead(
        workspace_id=workspace_id,
        total=sum(counts.values()),
        **counts,
    )
    await set_cached_summary(
        workspace_id,
        {**value.model_dump(mode="json"), "workspace_id": str(workspace_id)},
    )
    return value


async def export(uow: UnitOfWork, workspace_id: UUID, to_email: str) -> None:
    """Queue a CSV export job."""
    try:
        export_workspace_tasks.delay(
            str(workspace_id), to_email, current_user_id_ctx.get()
        )
    except OperationalError:
        raise ServiceUnavailableError from None
