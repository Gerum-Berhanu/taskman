# Redis

Taskman uses three Redis roles on separate URL settings (often one process, indexes `/0`, `/1`, `/2`):

| Role | Setting | Index | Failure policy |
|------|---------|-------|----------------|
| Cache | `REDIS_CACHE_URL` | `/0` | Fail-open |
| Rate limit | `REDIS_RATE_LIMIT_URL` | `/1` | Fail-closed (**503**) |
| Registration | `REDIS_REGISTRATION_URL` | `/2` | Fail-closed (**503**) |

Registration tickets are documented in [auth.md](auth.md#redis-ticket). This page covers rate limiting and task-summary caching.

All three clients try to connect at startup (`init_all_fail_open`). A failed client logs `redis_unavailable_at_startup` with `role`; the app still boots.

## Rate limiting

Per-route limits apply when `RATE_LIMIT_ENABLED=true` (default outside tests; pytest keeps it off unless a test opts in). Routes attach aliases from `app/rate_limit/dependencies.py` (for example `dependencies=[DomainWriteLimit]`).

Before the handler runs, the dependency resolves identity, hits Redis through `HITTERS`, and either allows or raises `RateLimitExceededError` (**429**, detail `Too many requests`, `Retry-After` from the algorithm). Backend failures log `rate_limit_backend_error` and raise **503** (`Service temporarily unavailable`).

Scopes are shared **budget classes**, not one counter per URL. Same scope name → same Redis key family for that identity.

| Scope | Identity | Intent | Default budget | Default algorithm |
|-------|----------|--------|----------------|-------------------|
| `auth.register` | IP | Account spam (start) | 3 / 1m | `token_bucket` |
| `auth.register.verify` | IP | OTP verify guesses | 10 / 1m | `token_bucket` |
| `auth.login` | IP | Credential stuffing | 5 / 1m | `token_bucket` |
| `auth.refresh` | IP | Refresh storms | 30 / 1m | `token_bucket` |
| `auth.logout` | IP | Logout + delete-all sessions | 10 / 1m | `sliding_window_counter` |
| `domain.read` | user id | Light reads | 100 / 1m | `sliding_window_counter` |
| `domain.write` | user id | CUD | 30 / 1m | `sliding_window_counter` |
| `domain.export` | user id | Export outlier | 5 / 1m | `leaky_bucket` |

Tune budgets and algorithms in the `SCOPES` dict. Auth register/login/refresh/logout/delete-all use auth aliases; `GET /auth/me` and `GET /auth/sessions` use `DomainReadLimit`; `DELETE /auth/sessions/{id}` uses `DomainWriteLimit`. Domain routers attach read / write / export accordingly.

```text
Redis key:  rl:{algorithm}:{scope}:{identity}
429 body:   {"detail": "Too many requests"}
429 header: Retry-After: <seconds>
```

Lua scripts return `{allowed (0|1), retry_after_ms}`. On deny, the dependency converts ms to whole seconds for `Retry-After` (`max(1, ceil(ms / 1000))`).

| Algorithm | Role |
|-----------|------|
| `sliding_window_counter` | Approximate weighted counter |
| `sliding_window_log` | Exact ZSET log |
| `fixed_window_counter` | Fixed cycle counter |
| `token_bucket` | Burst + steady refill |
| `leaky_bucket` | Strict min-gap (no burst) |

Dispatch is only via `HITTERS`. Identity: `RequireIPLimit` → `request.client.host`; `RequireUserLimit` → authenticated user id. Unknown client address on the IP path → **400**.

### Fail-closed

Rate limiting is on the critical path for routes that declare a limit:

- Real **429** only when Redis answered and the client is over budget. Never fake **429** when the check could not run.
- Until Redis is healthy and the process has a working rate-limit client (typically after restart), limited routes return **503**.

Kill switch: `RATE_LIMIT_ENABLED` / `settings.rate_limit_enabled`.

## Task summary caching

`GET /workspaces/{workspace_id}/tasks/summary` caches aggregated status counts. TTL defaults to **5 minutes** (`TASK_SUMMARY_CACHE_TTL_SECONDS`).

```text
cache:ws:{workspace_id}:tasks:summary
```

Value is JSON matching the summary response (`workspace_id` as a string for `json.dumps`).

1. **GET summary** - try cache; on hit return the dict (`TaskSummaryRead` coerces types).
2. **Miss** - SQL `GROUP BY status`, return, then `SET` with TTL.
3. **Mutate** (create / update / delete task) - `DELETE` the workspace key (fail-soft), in the async service (not `after_commit`; that hook is sync-only today).

### Fail-open

Caching is not on the critical path:

- Get/set/delete failures (`RedisError`, `TimeoutError`, corrupt JSON, invalid shape) → log `cache_backend_error` and continue (DB path for reads; mutation still succeeds).
- Other exceptions are not swallowed.

Log tags: [logging.md](logging.md).
