# Log event tags

Stable event tags for app logs. Tags are plain `str` constants in one module per scope under `app/observability/events/` (`http.py`, `infra.py`, `ops.py`, `domain.py`). This doc describes fields and when they fire. Envelope (`timestamp`, `level`, `category`, `logger`, `request_id`) comes from `app/observability/`.

Emit catalog events only via `EventLogger` in `app/observability/log_event.py` (wraps `log_event`). Bind once per module; method name is the level (use `log(level, ...)` when the level is dynamic):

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

Domain write successes pass `after_commit=uow` so the emit is queued on `UnitOfWork.after_commit` and runs only after a successful commit (rollback clears the queue). Errors, infra, HTTP, rate-limit, and mail transport stay **immediate** (omit `after_commit`).

Queryable admin audit history is **out of scope** until there is a real compliance or admin audit UI need (a future `audit_events` table, not app stdout logs). Do not add a Postgres `logs` table for app events.

## Persistence

| Sink | When |
|------|------|
| Stdout | When `LOG_TO_STDOUT=true` |
| Rotating file | When `LOG_TO_FILE=true` |
| JSON lines | When `LOG_AS_JSON=true` (text otherwise) |

JSON on stdout is the intended handoff for an external collector later. Taskman does **not** store app logs in Postgres. Settings: `LOG_LEVEL`, `LOG_AS_JSON`, `LOG_TO_FILE`, `LOG_TO_STDOUT`.

## Format

App events share one call shape: `logger.info(event, *, after_commit=None, exc_info=False, **fields)` (also `debug` / `warning` / `error`, or `log(level, ...)`). Field keys come from the catalog below: no prose, no `category=` in the payload. On failure inside an `except`, pass `exc_info=True`.

**Text** (`LOG_AS_JSON=false`): envelope then `event key=value ...`. Values for `detail` / `subject` are `repr`'d (may contain spaces). Tag-only events are just the event string.

```text
2026-01-01 12:00:00Z | WARNING | http | app.exceptions | req-1 | validation_error actor_id=- detail='Field required' error_count=1
```

**JSON** (`LOG_AS_JSON=true`): same envelope keys as top-level fields, plus `event` (catalog tag) and `fields` (attr object; `{}` if tag-only). No top-level rendered `message` for app events: do not nest attrs under a `message` object. Third-party / non-catalog logs (no `event` on the record) keep a `message` string. When a traceback is attached, JSON also has `exception`.

```json
{
  "timestamp": "2026-01-01 12:00:00Z",
  "level": "WARNING",
  "category": "http",
  "logger": "app.exceptions",
  "request_id": "req-1",
  "event": "validation_error",
  "fields": {"actor_id": "-", "detail": "Field required", "error_count": 1}
}
```

- Domain success tags: past tense (`tasks_created`, `user_registered`). HTTP/infra/errors: noun or `*_error` / `*_failed`.
- Ids as strings; missing actor/session/user-like ids -> `-`.
- **HTTP split:** `http_access` owns request outcome (`method`, `path`, `status`, `duration_ms`). Handler / rate-limit tags carry only extra context (`actor_id`+`detail`, or `scope`+`ip`/`user_id`). Join on envelope `request_id` when you need both.

## Category

Closed set: `http` | `domain` | `infra` | `ops`.  
`CategoryFilter` walks the logger name upward (`app.tasks.service` -> `app.tasks` -> ...) until a prefix in the map matches; unknown -> `ops`. More specific prefixes win (for example `app.tasks.jobs` over `app.tasks`). No `extra=` at call sites: put the logger under the right prefix.

| Logger-name prefix | category |
|--------------------|----------|
| Domain packages (`app.auth`, `app.users`, `app.tasks`, `app.workspaces`, `app.workspace_members`) | `domain` |
| `app.infrastructure` | `infra` |
| `app.middleware` | `http` |
| `app.exceptions` | `http` |
| `app.rate_limit` | `http` |
| Domain `jobs` modules | `ops` |
| `app.main` | `ops` |

**Intentional mismatches** (tag name != envelope category; package wins):

| Tag | Logger package | Envelope |
|-----|----------------|----------|
| `cache_backend_error` | `app.tasks.service` | `domain` (not `infra`) |

## Catalog

Inventory matches current `log_event` call sites. Section header = expected envelope category. Import tags from `app.observability.events.<scope>` (e.g. `from app.observability.events.http import HTTP_ACCESS`).

### `http` - `app.observability.events.http` (`app.middleware.*`, `app.exceptions`, `app.rate_limit.*`)

Access log: `AccessLogMiddleware` (`app/middleware/access_log.py`). App/validation errors: `app/exceptions.py`. Rate limits: `app/rate_limit/dependencies.py`.

| Tag | Level | When | Fields |
|-----|-------|------|--------|
| `http_access` | `INFO` (`DEBUG` for `/health`, `/favicon.ico`) | After each request | `method`, `path`, `status`, `duration_ms` |
| `rate_limit_exceeded` | `WARNING` | Redis limiter blocked (429) | `scope`, plus `ip` or `user_id` |
| `rate_limit_backend_error` | `ERROR` + tb | Limiter backend failed; request gets **503** (fail-closed) | `scope`, plus `ip` or `user_id` |
| `app_error` | `WARNING` if 4xx else `ERROR` | Handled `AppError` | `actor_id`, `detail` |
| `validation_error` | `WARNING` | FastAPI/Pydantic `RequestValidationError` (422); client gets FastAPI list `detail`; log uses first error `msg` plus count | `actor_id`, `detail`, `error_count` |
| `unhandled_error` | `ERROR` + tb | Bare `Exception` (500 path) | `actor_id`, `detail` |

Login/refresh failures surface as `app_error`, not service tags.

### `infra` - `app.observability.events.infra` (`app.infrastructure.*`)

| Tag | Level | When | Fields |
|-----|-------|------|--------|
| `redis_unavailable_at_startup` | `ERROR` + tb | One Redis client failed init at startup; app continues (`init_fail_open`) | `role` (`cache`, `rate_limit`, or `registration`) |
| `email_sent` | `INFO` | Mail accepted | `email`, `subject` |
| `email_send_failed` | `ERROR` + tb | Send raised; caller still succeeds | `email`, `subject` |
| `email_skipped` | `INFO` | `EMAIL_ENABLED=false` | `email`, `reason` (`email_disabled`), `subject` |

### `ops` - `app.observability.events.ops` (domain `jobs.py` modules)

| Tag | Level | When | Fields |
|-----|-------|------|--------|
| `after_commit_failed` | `ERROR` + tb | `after_commit` callback raised after commit (HTTP outcome unchanged; welcome enqueue included) | - |
| `task_export_sent` | `INFO` | Export finished (CSV + mailer) | `workspace_id`, `email`, `actor_id`, `subject` |
| `task_export_failed` | `ERROR` + tb | Export job failed after a successful **202** publish | `workspace_id`, `email`, `actor_id` |
| `client_sessions_purged` | `INFO` | Purge job deleted expired sessions (Beat-scheduled or manual CLI) | `deleted` |
| `client_sessions_purge_failed` | `ERROR` + tb | Purge job raised; Celery worker fails the task / CLI exits non-zero | - |

### `domain` - `app.observability.events.domain` (domain `service.py` modules; success tags use `after_commit=`)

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
| `tasks_deleted` | `INFO` | Task collection delete (batch; even when `count == 1`; `count` = rows deleted) | `workspace_id`, `count`, `actor_id` |
| `cache_backend_error` | `ERROR` + tb | Task-summary Redis get/set/delete failed; fail-open | `op`, `key` (+ `workspace_id` on delete) |

### Not logged

- Successful token refresh
- `GET` list/detail reads (including summary cache hit/miss)
- Failed login / invalid refresh (covered by `app_error`)
