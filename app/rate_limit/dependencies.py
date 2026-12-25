"""Per-route Redis rate-limit dependencies and scope presets."""

import math
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, Literal

from fastapi import Depends, Request
from redis.exceptions import RedisError

from app.auth.dependencies import CurrentUserDep
from app.core.config import settings
from app.exceptions import (
    RateLimitExceededError,
    ServiceUnavailableError,
    UnknownClientError,
)
from app.infrastructure.redis.lua_loader import LuaScriptName
from app.observability.events.http import RATE_LIMIT_BACKEND_ERROR, RATE_LIMIT_EXCEEDED
from app.observability.log_event import EventLogger
from app.rate_limit.algorithm import HITTERS

# Redis outages, timeouts, and missing scripts when init failed at startup.
_BACKEND_ERRORS = (RedisError, TimeoutError, KeyError)


logger = EventLogger(__name__)

IdentityMode = Literal["ip", "user"]


@dataclass(frozen=True, slots=True)
class ScopeSpec:
    """Budget for one named rate-limit scope."""

    identity: IdentityMode
    limit: int
    algorithm: LuaScriptName
    window: timedelta = timedelta(minutes=1)


# Single place to tune budgets. Same scope name => shared Redis counter.
SCOPES: dict[str, ScopeSpec] = {
    "auth.register": ScopeSpec(identity="ip", limit=3, algorithm="token_bucket"),
    "auth.register.verify": ScopeSpec(
        identity="ip", limit=10, algorithm="token_bucket"
    ),
    "auth.login": ScopeSpec(identity="ip", limit=5, algorithm="token_bucket"),
    "auth.refresh": ScopeSpec(identity="ip", limit=30, algorithm="token_bucket"),
    "auth.logout": ScopeSpec(
        identity="ip", limit=10, algorithm="sliding_window_counter"
    ),
    "domain.read": ScopeSpec(
        identity="user", limit=100, algorithm="sliding_window_counter"
    ),
    "domain.write": ScopeSpec(
        identity="user", limit=30, algorithm="sliding_window_counter"
    ),
    "domain.export": ScopeSpec(identity="user", limit=5, algorithm="leaky_bucket"),
}


class _RequireLimit:
    """Shared Redis hit pipeline; constructed from a SCOPES entry."""

    def __init__(self, scope: str) -> None:
        spec = SCOPES[scope]
        self.scope = scope
        self.limit = spec.limit
        self.window = spec.window
        self.algorithm: LuaScriptName = spec.algorithm

    async def _enforce_limit(self, identifier: str, log_kwargs: dict) -> None:
        """Hit the limiter for identifier.

        No-op when rate limiting is disabled. Redis failures fail the request
        closed with 503.
        """
        if not settings.rate_limit_enabled:
            return

        rl = HITTERS[self.algorithm]
        try:
            result = await rl.hit(
                scope=self.scope,
                identity=identifier,
                limit=self.limit,
                window=self.window,
            )
        except _BACKEND_ERRORS:
            logger.error(
                RATE_LIMIT_BACKEND_ERROR,
                exc_info=True,
                scope=self.scope,
                **log_kwargs,
            )
            raise ServiceUnavailableError from None

        if not result.allowed:
            logger.warning(
                RATE_LIMIT_EXCEEDED,
                scope=self.scope,
                **log_kwargs,
            )
            retry_after = max(1, math.ceil(result.retry_after_ms / 1000))
            raise RateLimitExceededError(retry_after)


class RequireUserLimit(_RequireLimit):
    async def __call__(self, current_user: CurrentUserDep) -> None:
        user_id = str(current_user.id)
        await self._enforce_limit(user_id, {"user_id": user_id})


class RequireIPLimit(_RequireLimit):
    async def __call__(self, request: Request) -> None:
        if not request.client:
            raise UnknownClientError
        ip = request.client.host
        await self._enforce_limit(ip, {"ip": ip})


def _limit_dep(scope: str) -> Any:
    """Build Depends(...) from SCOPES; picks IP vs user by identity mode."""
    spec = SCOPES[scope]
    cls = RequireIPLimit if spec.identity == "ip" else RequireUserLimit
    return Depends(cls(scope))


AuthRegisterLimit = _limit_dep("auth.register")
AuthRegisterVerifyLimit = _limit_dep("auth.register.verify")
AuthLoginLimit = _limit_dep("auth.login")
AuthRefreshLimit = _limit_dep("auth.refresh")
AuthLogoutLimit = _limit_dep("auth.logout")
DomainReadLimit = _limit_dep("domain.read")
DomainWriteLimit = _limit_dep("domain.write")
DomainExportLimit = _limit_dep("domain.export")
