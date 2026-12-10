# Taskman docs

| File | Purpose |
|------|---------|
| [api-responses.md](api-responses.md) | HTTP response categories (resources, operations, dual error shapes) |
| [auth-cookies.md](auth-cookies.md) | Access Bearer + HttpOnly refresh/device cookies; session purge via Beat |
| [caching.md](caching.md) | Task summary Redis cache (TTL, keys, fail-open, invalidation) |
| [commit-messages.md](commit-messages.md) | How we write git commits |
| [../README.md](../README.md#database-connection-pool) | Database pool env (`DB_POOL_*`), Compose per-process sizing |
| [services.md](services.md) | Public vs private service methods (API DTOs vs `_` helpers) |
| [email.md](email.md) | SMTP + Jinja HTML; Celery worker + Beat (mail, export, session purge) |
| [registration-otp.md](registration-otp.md) | Email OTP registration tickets (202 start / 201 verify); optional `ALLOWED_EMAIL_DOMAINS` |
| [pr-guide.md](pr-guide.md) | How we write pull request descriptions |
| [log-events.md](log-events.md) | Log event tags, `log_event` / `after_commit`, scope modules, sinks |
| [project-requirements.md](project-requirements.md) | Capstone project spec (target system) |
| [rate-limiting.md](rate-limiting.md) | Redis rate limiting (fail-closed **503**; **429** when over budget) |
| [writing-readme.md](writing-readme.md) | Standards for the root README |

## App package layout (high level)

| Path | Role |
|------|------|
| `app/core/` | Shared primitives (config, time, request context) |
| `app/observability/` | Logging setup, `log_event`, event tag modules (`events/`) |
| `app/exceptions.py` | Shared error base + FastAPI JSON error handlers |
| `app/schemas.py` | Shared API envelopes (`OperationResponse`, `OperationStatus`) |
| `app/models.py` | Shared ORM base |
| `app/middleware/` | ASGI middleware (`AccessLogMiddleware`, request id) |
| `app/auth/`, `app/users/` | Authentication, sessions, users, and registration |
| `app/workspaces/`, `app/workspace_members/` | Workspace routes, services, models, and RBAC |
| `app/tasks/` | Task routes, service, model, cache, and export job |
| `app/rate_limit/` | Route rate-limit dependencies and algorithms |
| `app/infrastructure/database/` | Engine (pool from `DB_POOL_*` settings), session factory, and `UnitOfWork` |
| `app/infrastructure/email/` | Mail orchestration + providers + templates |
| `app/infrastructure/messaging/` | Celery app and Beat schedule |
| `app/infrastructure/redis/` | Redis clients, operations, and Lua scripts |
