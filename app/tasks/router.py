"""Tasks HTTP endpoints."""

from fastapi import APIRouter, Depends
from pydantic import UUID4
from starlette.status import HTTP_201_CREATED, HTTP_202_ACCEPTED, HTTP_204_NO_CONTENT

from app.auth.dependencies import CurrentUserDep, get_current_user
from app.infrastructure.database.dependencies import UowDep
from app.rate_limit.dependencies import (
    DomainExportLimit,
    DomainReadLimit,
    DomainWriteLimit,
)
from app.schemas import OperationResponse, OperationStatus
from app.tasks import service as tasks_service
from app.tasks.schemas import (
    TaskCreateBatch,
    TaskDeleteBatch,
    TaskRead,
    TaskSummaryRead,
    TaskUpdate,
)
from app.workspace_members.schemas import WorkspaceMemberRole
from app.workspace_members.dependencies import RequireRole

router = APIRouter(
    prefix="/workspaces/{workspace_id}/tasks",
    tags=["tasks"],
    dependencies=[Depends(get_current_user, scope="function")],
)


VIEWER = WorkspaceMemberRole.VIEWER
EDITOR = WorkspaceMemberRole.EDITOR
OWNER = WorkspaceMemberRole.OWNER


@router.post(
    "",
    response_model=list[TaskRead],
    status_code=HTTP_201_CREATED,
    dependencies=[DomainWriteLimit, Depends(RequireRole(EDITOR))],
)
async def create_task(
    payload: TaskCreateBatch, workspace_id: UUID4, uow: UowDep
) -> list[TaskRead]:
    """Bulk-create tasks (non-empty array body). Requires editor or above."""
    return await tasks_service.create(uow, payload, workspace_id)


@router.get(
    "/summary",
    response_model=TaskSummaryRead,
    dependencies=[DomainReadLimit, Depends(RequireRole(VIEWER))]
)
async def get_task_summary(
    workspace_id: UUID4, uow: UowDep
) -> TaskSummaryRead:
    return await tasks_service.summary(uow, workspace_id)


@router.post(
    "/export",
    status_code=HTTP_202_ACCEPTED,
    response_model=OperationResponse[None],
    dependencies=[DomainExportLimit, Depends(RequireRole(VIEWER))],
)
async def export_tasks(
    workspace_id: UUID4,
    uow: UowDep,
    current_user: CurrentUserDep,
) -> OperationResponse[None]:
    """Start a CSV export emailed to the current user; returns 202 accepted."""
    await tasks_service.export(
        uow, workspace_id,
        to_email=current_user.email,
    )
    return OperationResponse[None](
        status=OperationStatus.ACCEPTED,
        message="Export started; you will receive an email when ready"
    )


@router.get(
    "/{task_id}",
    response_model=TaskRead,
    dependencies=[DomainReadLimit, Depends(RequireRole(VIEWER))]
)
async def get_task(
    workspace_id: UUID4, task_id: UUID4, uow: UowDep
) -> TaskRead:
    return await tasks_service.get(uow, workspace_id, task_id)


@router.get(
    "",
    response_model=list[TaskRead],
    dependencies=[DomainReadLimit, Depends(RequireRole(VIEWER))]
)
async def list_tasks(
    workspace_id: UUID4, uow: UowDep
) -> list[TaskRead]:
    return await tasks_service.list_all(uow, workspace_id)


@router.patch(
    "/{task_id}",
    response_model=TaskRead,
    dependencies=[DomainWriteLimit, Depends(RequireRole(EDITOR))]
)
async def update_task(
    workspace_id: UUID4,
    task_id: UUID4,
    payload: TaskUpdate,
    uow: UowDep,
) -> TaskRead:
    """Partial update (omit unchanged fields). Requires editor or above."""
    return await tasks_service.update(uow, workspace_id, task_id, payload)


@router.delete(
    "",
    status_code=HTTP_204_NO_CONTENT,
    dependencies=[DomainWriteLimit, Depends(RequireRole(OWNER))]
)
async def delete_task(
    payload: TaskDeleteBatch,
    workspace_id: UUID4,
    uow: UowDep
) -> None:
    """Bulk-delete tasks by id array in the body. Requires owner."""
    await tasks_service.delete(uow, workspace_id, payload)
