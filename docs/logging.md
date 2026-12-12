# Log event tags

Stable event tags for app logs. Tags are plain `str` constants under `app/observability/events/` (`http.py`, `infra.py`, `ops.py`, `domain.py`). Envelope fields (`timestamp`, `level`, `category`, `logger`, `request_id`) come from `app/observability/`.

Emit catalog events only via `EventLogger` in `app/observability/log_event.py`:

```python
from app.observability.events.domain import TASKS_CREATED
from app.observability.log_event import EventLogger

logger = EventLogger(__name__)

logger.info(
    TASKS_CREATED,
    after_commit=uow,
    workspace_id=workspace_id,
    count=len(created),
)
```

Domain write successes pass `after_commit=uow` so the emit runs only after a successful commit. Errors, infra, HTTP, rate-limit, and mail transport stay immediate (omit `after_commit`).

Queryable admin audit history is out of scope until there is a real audit UI need. Do not add a Postgres `logs` table for app events.

## Persistence

| Sink | When |
|------|------|
| Stdout | `LOG_TO_STDOUT=true` |
| Rotating file | `LOG_TO_FILE=true` |
| JSON lines | `LOG_AS_JSON=true` (text otherwise) |

JSON on stdout is the intended handoff for an external collector. Settings: `LOG_LEVEL`, `LOG_AS_JSON`, `LOG_TO_FILE`, `LOG_TO_STDOUT`.

## Format

Call shape: `logger.info(event, *, after_commit=None, exc_info=False, **fields)` (also `debug` / `warning` / `error`, or `log(level, ...)`). Field keys come from the catalog below. On failure inside `except`, pass `exc_info=True`.

**Text** (`LOG_AS_JSON=false`): envelope then `event key=value ...`.

**JSON** (`LOG_AS_JSON=true`): envelope keys at top level, plus `event` and `fields` (object; `{}` if tag-only). No top-level rendered `message` for app events. Third-party logs keep a `message` string. Tracebacks add `exception`.

- Domain success tags: past tense (`tasks_created`, `user_registered`). HTTP/infra/errors: noun or `*_error` / `*_failed`.
- Ids as strings; missing actor/session/user-like ids → `-`.
- **HTTP split:** `http_access` owns request outcome (`method`, `path`, `status`, `duration_ms`). Handler / rate-limit tags carry extra context only. Join on `request_id` when you need both.

## Category

Closed set: `http` | `domain` | `infra` | `ops`.

`CategoryFilter` walks the logger name upward until a prefix matches; unknown → `ops`. More specific prefixes win (for example `app.tasks.jobs` over `app.tasks`).

| Logger-name prefix | category |
|--------------------|----------|
| Domain packages (`app.auth`, `app.users`, `app.tasks`, `app.workspaces`, `app.workspace_members`) | `domain` |
| `app.infrastructure` | `infra` |
| `app.middleware`, `app.exceptions`, `app.rate_limit` | `http` |
| Domain `jobs` modules | `ops` |
| `app.main` | `ops` |

Intentional mismatch: `cache_backend_error` is emitted from `app.tasks.service` so the envelope category is `domain`, not `infra`.

## Catalog

Import tags from `app.observability.events.<scope>`.

### `http`

| Tag | Level | When | Fields |
|-----|-------|------|--------|
| `http_access` | `INFO` (`DEBUG` for `/health`, `/favicon.ico`) | After each request | `method`, `path`, `status`, `duration_ms` |
| `rate_limit_exceeded` | `WARNING` | Limiter blocked (**429**) | `scope`, plus `ip` or `user_id` |
| `rate_limit_backend_error` | `ERROR` + tb | Limiter backend failed; **503** | `scope`, plus `ip` or `user_id` |
| `app_error` | `WARNING` if 4xx else `ERROR` | Handled `AppError` | `actor_id`, `detail` |
| `validation_error` | `WARNING` | `RequestValidationError` (**422**) | `actor_id`, `detail`, `error_count` |
| `unhandled_error` | `ERROR` + tb | Bare `Exception` (**500**) | `actor_id`, `detail` |

Login/refresh failures surface as `app_error`, not service tags.

### `infra`

| Tag | Level | When | Fields |
|-----|-------|------|--------|
| `redis_unavailable_at_startup` | `ERROR` + tb | One Redis client failed init; app continues | `role` (`cache`, `rate_limit`, or `registration`) |
| `email_sent` | `INFO` | Mail accepted | `email`, `subject` |
| `email_send_failed` | `ERROR` + tb | Send raised; caller still succeeds | `email`, `subject` |
| `email_skipped` | `INFO` | `EMAIL_ENABLED=false` | `email`, `reason` (`email_disabled`), `subject` |

### `ops`

| Tag | Level | When | Fields |
|-----|-------|------|--------|
| `after_commit_failed` | `ERROR` + tb | `after_commit` callback raised after commit | - |
| `task_export_sent` | `INFO` | Export finished | `workspace_id`, `email`, `actor_id`, `subject` |
| `task_export_failed` | `ERROR` + tb | Export failed after a successful **202** | `workspace_id`, `email`, `actor_id` |
| `client_sessions_purged` | `INFO` | Purge deleted expired sessions | `deleted` |
| `client_sessions_purge_failed` | `ERROR` + tb | Purge job raised | - |

### `domain`

Success tags use `after_commit=`.

| Tag | Level | When | Fields |
|-----|-------|------|--------|
| `user_registered` | `INFO` | User created | `user_id`, `email` |
| `user_login_succeeded` | `INFO` | Login issued tokens | `user_id` |
| `user_logout` | `INFO` | One session deleted | `user_id`, `session_id` |
| `user_logout_all` | `INFO` | Other sessions deleted; `session_id` is the kept current session | `user_id`, `session_id` |
| `workspace_created` | `INFO` | Workspace created | `workspace_id`, `owner_id` |
| `workspace_member_added` | `INFO` | Member row created | `workspace_id`, `member_id`, `role`, `actor_id` |
| `tasks_created` | `INFO` | Task collection create (batch; even when `count == 1`) | `workspace_id`, `count`, `actor_id` |
| `task_updated` | `INFO` | Task updated | `workspace_id`, `task_id`, `actor_id` |
| `tasks_deleted` | `INFO` | Task collection delete; `count` = rows deleted | `workspace_id`, `count`, `actor_id` |
| `cache_backend_error` | `ERROR` + tb | Summary Redis get/set/delete failed; fail-open | `op`, `key` (+ `workspace_id` on delete) |

### Not logged

- Successful token refresh
- `GET` list/detail reads (including summary cache hit/miss)
- Failed login / invalid refresh (covered by `app_error`)
