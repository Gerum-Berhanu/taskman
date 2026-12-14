# Code documentation

Conventions for docstrings and comments in Taskman.

Documentation must reflect actual behavior. Never document assumptions or intended behavior that the implementation does not guarantee.

## Docstrings

Use Google-style docstrings when they add meaningful non-obvious information.

### When to write them

**Modules:** Responsibility when the name and contents are not enough.

```python
"""HttpOnly auth cookie helpers for routes (services stay cookie-agnostic)."""
```

**Classes:** Responsibilities, lifecycle, or invariants.

```python
class UnitOfWork:
    """Manage database transactions and after-commit callbacks."""
```

**Functions and methods:** Write a docstring when the name, signature, and a short read of the body are not enough. Prioritize:

- Extra effects you would not guess from the name (writes, queues, delayed work, fail-open vs fail-closed)
- Domain rules the types do not express (caps, allowlists, attempt limits)
- Cases where the name or types suggest the wrong outcome (e.g. "get" that treats missing as forbidden, not absent)

Do not document every `AppError` a service or route may raise. In Taskman those usually propagate to FastAPI exception handlers; Python callers are not expected to catch them.

### Format

Summary line first (imperative: "Create a workspace"). Prefer a single-line docstring when that is enough. Add an extended description and optional sections only when they help:

- **Args** / **Returns** / **Yields** when the meaning is not obvious from types and names
- **Raises** only when the Python caller is expected to `except` and handle that error. Do not use `Raises` for errors meant to bubble to the global HTTP exception handlers (typical `AppError` subclasses)
- Other sections (`Attributes`, `Examples`, `Notes`, `Warnings`) when they add real value

Do not include empty sections. Do not restate types. Do not mechanically document every parameter.

If part of the extended description is really about an arg, return value, raised error, usage example, or another section topic, put it in that section instead of leaving it as free prose. For example, return-value details go under `Returns:`; call-site usage goes under `Examples:`. Keep the extended description for behavior that does not fit a section (side effects, fail-open policy, ordering).

In the extended description, write plain sentences. Do not invent label-colon lines (`Fail-open:`, `Policy:`); those read as Google sections. Put policy notes in prose instead.

```python
async def get_cached_summary(workspace_id: UUID) -> dict[str, Any] | None:
    """Return cached summary JSON.

    Redis errors are logged and treated as a cache miss (fail-open).

    Returns:
        Parsed JSON, or None on miss or Redis failure.
    """
```

When a parameter needs explanation beyond its name:

```python
async def log(
    self,
    event: str,
    *,
    after_commit: SupportsAfterCommit | None = None,
) -> None:
    """Log event now, or queue until a successful UoW commit.

    Args:
        after_commit: When set, emit only after that unit of work commits.
    """
```

When the caller must catch a specific error (not an `AppError` that handlers own):

```python
async def create_pending(*, email: str, hashed_password: str, otp_hash: str) -> UUID:
    """Store a pending registration and return its opaque id.

    Raises:
        RedisError: Propagates so callers can fail closed.
    """
```

### Google-styled Docstring Example

Section layout reference (illustrative only; do not stuff every section into real callables). `Yields` is for generators; `Attributes` is for classes.

```python
async def fetch_page(
    client: Redis,
    key: str,
    *,
    max_bytes: int = 65_536,
) -> bytes:
    """Load a page blob from Redis.

    Truncates oversized values and leaves the key unchanged.

    Args:
        max_bytes: Soft cap; longer values are truncated before return.

    Returns:
        The raw page bytes (possibly truncated). Empty if the key is missing.

    Raises:
        RedisError: Propagates so the caller can fail closed.

    Notes:
        Callers that need atomic truncate-and-store should use a Lua script instead.

    Warnings:
        Truncation is not written back to Redis.

    Examples:
        data = await fetch_page(redis, "page:1", max_bytes=1024)
    """
```

Generator / class counterparts:

```python
"""
Yields:
    Each matching row as it is streamed.

Attributes:
    window: Sliding window length used by hit().
"""
```

## Comments

Comments clarify a specific part of an implementation. Prefer why over what. Keep them next to the code they explain. Use complete sentences and simple language. Update or remove them when the code changes.

Write a comment for non-obvious choices, workarounds, business rules, edge cases, or important ordering. Skip comments that only translate code, repeat names/types/docstrings, or describe obvious operations.

Avoid:

```python
# Increment the counter.
counter += 1
```

Prefer:

```python
# Execute callbacks only after the transaction commits successfully.
for callback in self._after_commit_callbacks:
    callback()
```
