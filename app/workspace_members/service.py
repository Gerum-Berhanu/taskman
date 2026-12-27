"""Workspace membership use cases and queries."""

from collections.abc import Collection
from uuid import UUID

from sqlalchemy.exc import IntegrityError
from sqlmodel import col, select

from app.core.request_context import current_user_id_ctx
from app.infrastructure.database.unit_of_work import UnitOfWork
from app.observability.events.domain import WORKSPACE_MEMBER_ADDED
from app.observability.log_event import EventLogger
from app.users import service as users_service
from app.users.exceptions import UserNotFoundError
from app.workspace_members.exceptions import MembershipAlreadyExistsError
from app.workspace_members.models import WorkspaceMember
from app.workspace_members.schemas import (
    MemberInfoRead,
    WorkspaceMemberCreate,
    WorkspaceMemberRead,
    WorkspaceMemberRole,
)
from app.workspaces.exceptions import WorkspaceForbiddenError

logger = EventLogger(__name__)


def _to_read(member: WorkspaceMember) -> WorkspaceMemberRead:
    return WorkspaceMemberRead.model_validate(member, from_attributes=True)


async def create(
    uow: UnitOfWork, workspace_id: UUID, payload: WorkspaceMemberCreate
) -> WorkspaceMemberRead:
    """Add a member. Missing workspace is treated as forbidden, not not-found."""
    from app.workspaces import service as workspaces_service

    await workspaces_service.get(uow, workspace_id)
    user = await users_service.get(uow, payload.user_id)
    if user is None:
        raise UserNotFoundError
    if await uow.session.get(WorkspaceMember, (workspace_id, user.id)) is not None:
        raise MembershipAlreadyExistsError

    member = WorkspaceMember(
        workspace_id=workspace_id,
        user_id=payload.user_id,
        role=payload.role.value,
    )
    try:
        uow.session.add(member)
        await uow.session.flush()
        await uow.session.refresh(member)
    except IntegrityError:
        raise MembershipAlreadyExistsError from None
    logger.info(
        WORKSPACE_MEMBER_ADDED,
        after_commit=uow,
        workspace_id=workspace_id,
        member_id=member.user_id,
        role=member.role,
        actor_id=current_user_id_ctx.get(),
    )
    return _to_read(member)


async def get(
    uow: UnitOfWork, workspace_id: UUID, user_id: UUID
) -> WorkspaceMemberRead | None:
    member = await uow.session.get(WorkspaceMember, (workspace_id, user_id))
    return None if member is None else _to_read(member)


async def get_role(
    uow: UnitOfWork, workspace_id: UUID, user_id: UUID
) -> WorkspaceMemberRole:
    """Return the member's role. Unlike get, missing membership is an error, not None."""
    member = await uow.session.get(WorkspaceMember, (workspace_id, user_id))
    if member is None:
        raise WorkspaceForbiddenError
    return WorkspaceMemberRole(member.role)


async def list_user_memberships(
    uow: UnitOfWork, user_id: UUID
) -> list[WorkspaceMember]:
    result = await uow.session.exec(
        select(WorkspaceMember).where(WorkspaceMember.user_id == user_id)
    )
    return list(result.all())


async def list_members_info(
    uow: UnitOfWork, workspace_id: UUID
) -> list[MemberInfoRead]:
    """Return the workspace's members with their emails, earliest joined first."""
    result = await uow.session.exec(
        select(WorkspaceMember)
        .where(WorkspaceMember.workspace_id == workspace_id)
        .order_by(col(WorkspaceMember.joined_at), col(WorkspaceMember.user_id))
    )
    members = result.all()
    users = await users_service.list_by_ids(uow, [m.user_id for m in members])
    emails = {user.id: user.email for user in users}
    return [
        MemberInfoRead(
            user_id=member.user_id,
            email=emails[member.user_id],
            role=WorkspaceMemberRole(member.role),
            joined_at=member.joined_at,
        )
        for member in members
        # A user deleted between the two queries has no email to show.
        if member.user_id in emails
    ]


async def list_in_workspace(
    uow: UnitOfWork, workspace_id: UUID, user_ids: Collection[UUID]
) -> list[WorkspaceMember]:
    if not user_ids:
        return []
    result = await uow.session.exec(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            col(WorkspaceMember.user_id).in_(user_ids),
        )
    )
    return list(result.all())
