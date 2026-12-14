"""Hash get/set/incr helpers as a RedisClient mixin."""

from typing import Any, cast

from app.infrastructure.redis.ops.protocol import RedisConn


class HashOpsMixin:
    async def set_hash(
        self: RedisConn,
        key: str,
        mapping: dict[str, str],
        *,
        ttl_seconds: int,
    ) -> None:
        """Store a hash and set its TTL in seconds.

        Args:
            mapping: Field values must already be strings.
        """
        # redis-py stubs use TypeVars on Mapping; pyright rejects dict[str, str].
        payload = cast(Any, mapping)
        async with self.get_client.pipeline(transaction=True) as pipe:
            pipe.hset(key, mapping=payload)
            pipe.expire(key, ttl_seconds)
            await pipe.execute()

    async def get_hash(self: RedisConn, key: str) -> dict[str, str] | None:
        """Return all hash fields, or None when the key is missing/empty."""
        data = await self.get_client.hgetall(key)
        if not data:
            return None
        return {str(k): str(v) for k, v in data.items()}

    async def hincrby(
        self: RedisConn, key: str, field: str, amount: int = 1
    ) -> int:
        """Atomically increment a hash integer field; returns the new value."""
        return int(await self.get_client.hincrby(key, field, amount))
