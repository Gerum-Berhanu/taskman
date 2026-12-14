"""Authentication dependencies."""

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.auth import service as auth_service
from app.core.request_context import current_user_id_ctx
from app.infrastructure.database.dependencies import UowDep
from app.users.schemas import UserRead


bearer_scheme = HTTPBearer()


async def get_current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials, Depends(bearer_scheme)],
    uow: UowDep,
) -> AsyncGenerator[UserRead, None]:
    """Resolve the Bearer user and bind the id on request.state and current_user_id_ctx for the request."""
    user = await auth_service.get_user_from_token(uow, credentials.credentials)
    actor_id = str(user.id)
    request.state.actor_id = actor_id
    actor_ctx = current_user_id_ctx.set(actor_id)
    try:
        yield user
    finally:
        current_user_id_ctx.reset(actor_ctx)


CurrentUserDep = Annotated[UserRead, Depends(get_current_user, scope="function")]
