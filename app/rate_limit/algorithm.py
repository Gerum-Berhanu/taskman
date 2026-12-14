"""Rate-limit algorithm strategies (Redis Lua hit + result type)."""

from dataclasses import dataclass
from datetime import timedelta
from typing import TypedDict, Unpack
from uuid import uuid4

from redis.typing import EncodableT

from app.core.timeutils import utcnow
from app.infrastructure.redis.client import redis_clients
from app.infrastructure.redis.lua_loader import LuaScriptName


@dataclass(frozen=True)
class RateLimitResult:
    """Outcome of one rate-limit check.

    Attributes:
        retry_after_ms: Suggested wait before retrying; 0 when allowed.
    """

    allowed: bool
    retry_after_ms: int


class HitKwargs(TypedDict):
    scope: str
    identity: str
    limit: int
    window: timedelta


class ExtraArgvKwargs(TypedDict):
    now_ms: int


class RateLimitAlgorithm:
    """Run one Lua script per hit. Subclasses supply extra script arguments via extra_argv."""

    def __init__(self, script_name: LuaScriptName) -> None:
        self.script_name: LuaScriptName = script_name

    def extra_argv(self, **kwargs: Unpack[ExtraArgvKwargs]) -> tuple[EncodableT, ...]:
        return ()

    async def hit(self, **kwargs: Unpack[HitKwargs]) -> RateLimitResult:
        """Evaluate the Lua script for key rl:{script}:{scope}:{identity}.

        Script argv order is now_ms, window_ms, limit, then extra_argv.

        Raises:
            KeyError: Scripts were never registered because Redis init failed.
            RedisError: Redis is unavailable during the call.
        """
        key = f"rl:{self.script_name}:{kwargs["scope"]}:{kwargs["identity"]}"
        window_ms = int(kwargs["window"].total_seconds() * 1000)
        now_ms = self._get_now_ms()
        extras = self.extra_argv(now_ms=now_ms)

        allowed_flag, retry_after_ms = await redis_clients.rate_limit.scripts[
            self.script_name
        ](
            keys=[key],
            args=[now_ms, window_ms, kwargs["limit"], *extras],
        )

        return RateLimitResult(
            allowed=bool(int(allowed_flag)),
            retry_after_ms=int(retry_after_ms),
        )

    def _get_now_ms(self) -> int:
        return int(utcnow().timestamp() * 1000)


class SlidingWindowLog(RateLimitAlgorithm):
    def __init__(self) -> None:
        super().__init__("sliding_window_log")

    def extra_argv(self, **kwargs: Unpack[ExtraArgvKwargs]) -> tuple[EncodableT, ...]:
        # Unique sorted-set member per hit so concurrent hits in the same millisecond do not collide.
        member = f"{kwargs["now_ms"]}:{uuid4()}"
        return (member,)


HITTERS: dict[LuaScriptName, RateLimitAlgorithm] = {
    "fixed_window_counter": RateLimitAlgorithm("fixed_window_counter"),
    "leaky_bucket": RateLimitAlgorithm("leaky_bucket"),
    "sliding_window_counter": RateLimitAlgorithm("sliding_window_counter"),
    "sliding_window_log": SlidingWindowLog(),
    "token_bucket": RateLimitAlgorithm("token_bucket"),
}
