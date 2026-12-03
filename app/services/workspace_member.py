"""Workspace membership application services."""

from logging import INFO, getLogger
from uuid import UUID

from sqlalchemy.exc import IntegrityError

from app.exceptions import (
    MembershipAlreadyExistsError,
    WorkspaceForbiddenError,
)
from app.core.request_context import current_user_id_ctx
from app.dto.api.workspace_member import (
    WorkspaceMemberCreate,
    WorkspaceMemberRead,
    WorkspaceMemberRole,
)
from app.dto.repository import WorkspaceMemberCreateData, WorkspaceMemberRecord
from app.observability.events.domain import WORKSPACE_MEMBER_ADDED
from app.observability.log_event import log_event
from app.services.base import BaseService
from app.users import service as users_service
from app.users.exceptions import UserNotFoundError


logger = getLogger(__name__)


class WorkspaceMemberService(BaseService):
    """Add members and resolve roles within a workspace."""

    @staticmethod
    def _to_read(record: WorkspaceMemberRecord) -> WorkspaceMemberRead:
        return WorkspaceMemberRead.model_validate(record, from_attributes=True)

    async def create(
        self, workspace_id: UUID, payload: WorkspaceMemberCreate
    ) -> WorkspaceMemberRead:
        """Add a member; missing workspace looks like forbidden (no enumeration)."""
        workspace = await self._uow.workspaces.get(workspace_id)
        if workspace is None:
            # Same as non-member: do not reveal whether the workspace exists.
            raise WorkspaceForbiddenError

        user = await users_service.get(self._uow, payload.user_id)
        if user is None:
            raise UserNotFoundError

        membership = await self._uow.workspace_members.get(workspace_id, user.id)
        if membership is not None:
            raise MembershipAlreadyExistsError

        fields = WorkspaceMemberCreateData(
            workspace_id=workspace_id,
            user_id=payload.user_id,
            role=payload.role.value,
        )
        try:
            created = await self._uow.workspace_members.create(fields)
        except IntegrityError:
            raise MembershipAlreadyExistsError from None

        log_event(
            logger,
            INFO,
            WORKSPACE_MEMBER_ADDED,
            after_commit=self._uow,
            workspace_id=workspace_id,
            member_id=created.user_id,
            role=created.role,
            actor_id=current_user_id_ctx.get(),
        )
        return self._to_read(created)

    async def get(
        self, workspace_id: UUID, user_id: UUID
    ) -> WorkspaceMemberRead | None:
        """Return a membership if present."""
        membership = await self._uow.workspace_members.get(workspace_id, user_id)
        if membership is None:
            return None
        return self._to_read(membership)

    async def get_role(
        self, workspace_id: UUID, user_id: UUID
    ) -> WorkspaceMemberRole:
        """Return the user's role; missing workspace and non-member are both forbidden."""
        # Missing workspace and non-membership must be indistinguishable.
        membership = await self._uow.workspace_members.get(workspace_id, user_id)
        if membership is None:
            raise WorkspaceForbiddenError
        return WorkspaceMemberRole(membership.role)
