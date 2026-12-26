# Local development (host)

Run the API, Celery worker, and Celery Beat on your machine with the **development** profile. This is the non-Compose path. The root README covers Staging with Docker Compose.

You still need Postgres, Redis, and RabbitMQ reachable on the host. Installing them natively is fine. Using short-lived Docker containers **only for that infrastructure** is also fine and is often the easiest option on Windows. The application processes themselves stay on the host.

## Prerequisites

- Git
- Python 3.12+
- [uv](https://docs.astral.sh/uv/)
- PostgreSQL (local install or a container)
- Redis (local install or a container)
- RabbitMQ (local install or a container)
- Optional: [Just](https://github.com/casey/just), [Mailpit](https://mailpit.axllent.org/)

## 1. Install

From a clone of this repository:

```bash
uv sync
uv run pre-commit install
```

`uv sync` installs dev tools, including Ruff and pre-commit. The hook runs Ruff on commit. Details: [Lint and format](#8-lint-and-format).

## 2. Environment files

```bash
cp -r env-example env
```

Windows PowerShell:

```powershell
Copy-Item -Recurse env-example env
```

Config merge (see `app/core/config.py`): process environment wins over `env/.env.development`, which wins over `env/.env`. `TASKMAN_ENV` defaults to `development` when unset.

Edit `env/.env.development` so infra URLs point at your local services:

| Variable | Role |
|----------|------|
| `DATABASE_URL` | Async Postgres URL (`postgresql+asyncpg://USER:PASSWORD@HOST:PORT/DBNAME`) |
| `REDIS_CACHE_URL` | Cache (index `/0`) |
| `REDIS_RATE_LIMIT_URL` | Rate limit (index `/1`) |
| `REDIS_REGISTRATION_URL` | Registration tickets (index `/2`) |
| `RABBITMQ_URL` | Celery broker (`amqp://USER:PASSWORD@HOST:PORT//`) |
| `SECRET_KEY` | JWT signing secret (change the template value) |

Redis URL roles and failure policies: [redis.md](redis.md). Email/SMTP knobs (including Mailpit defaults in the development template): [email-and-jobs.md](email-and-jobs.md).

## 3. Start infrastructure

Bring up Postgres, Redis, and RabbitMQ so they match the host and ports in `env/.env.development`. Create the database named in `DATABASE_URL` if it does not exist yet.

Example: Redis and RabbitMQ in Docker while the app stays on the host (adjust published ports to match your env file):

```powershell
docker run -d --name redis_development -p 6379:6379 redis:8
docker run -d --name rabbitmq_development -p 5672:5672 -p 15672:15672 rabbitmq:4-management-alpine
```

Reuse those containers later with `docker start redis_development` and `docker start rabbitmq_development`.

Postgres can be a local install or its own container; point `DATABASE_URL` at it either way.

## 4. Migrate and run the API

```bash
just migrate
just dev
```

Without Just:

```bash
uv run alembic upgrade head
uv run fastapi dev --port 8000
```

- API docs: http://127.0.0.1:8000/docs
- Health: http://127.0.0.1:8000/health

Swagger UI and OpenAPI (`/docs`, `/redoc`, `/openapi.json`) are enabled only in the **development** profile. Staging, production, and test turn them off (`settings.docs_kwargs` in `app/core/config.py`).

How to authorize and use cookies: [auth.md](auth.md).

### Port already in use

`fastapi dev` runs a parent watcher plus a child worker. A dirty stop can leave the child holding the port.

Windows:

```powershell
netstat -ano | findstr ":8000"
taskkill /PID <pid> /T /F
```

Unix:

```bash
lsof -iTCP:8000 -sTCP:LISTEN
kill -9 <pid>
```

## 5. Celery worker and Beat

Run these in separate terminals (exactly **one** Beat per environment). On Windows use `--pool=solo` for the worker; on Unix you may omit it.

Beat writes `celerybeat-schedule` (plus `-wal` and `-shm`) in the current directory unless `--schedule` sets another path. `var/` is gitignored:

```bash
mkdir -p var
uv run celery -A app.infrastructure.messaging.celery_app worker --loglevel=INFO --pool=solo
uv run celery -A app.infrastructure.messaging.celery_app beat --loglevel=INFO --schedule=var/celerybeat-schedule
```

On Windows PowerShell, create the folder with `mkdir var` if it is missing.

Which jobs they run, publish failures, and manual purge: [email-and-jobs.md](email-and-jobs.md#celery--rabbitmq).

## 6. Optional: Mailpit

Configure and start Mailpit per [email-and-jobs.md](email-and-jobs.md#local-mailpit), then exercise registration in [auth.md](auth.md#local-mailpit-walkthrough).

## 7. Tests

```bash
just pytest
```

Uses `TASKMAN_ENV=test`. You still need Redis up for tests that touch Redis-backed paths. Rate-limit behavior under pytest: [redis.md](redis.md).

## 8. Lint and format

Ruff is the linter and formatter. Config lives in `pyproject.toml`. The pre-commit hook from [Install](#1-install) runs `ruff check` and `ruff format` on commit.

To run the same checks by hand:

```bash
uv run ruff check .
uv run ruff format --check .
```

When `ruff check` reports a finding:

1. Read the rule code and the message. Fix the code.
2. If the finding is marked `[*]`, `uv run ruff check --fix .` may apply the safe fix. Re-run check and format afterward.
3. Use `# noqa: <CODE>` only when the rule is wrong for that line and a code fix would be worse.
4. Leave project-wide rule selection in `pyproject.toml`. Do not disable a rule there to land a single change.

When `ruff format --check` fails, run `uv run ruff format .`, review the diff, and stage the result.

If the pre-commit hook fails, fix locally with the commands above, then commit again.

## What must be up

| Need | Without it |
|------|------------|
| Postgres | Migrations and most API routes fail |
| Redis | See [redis.md](redis.md) (rate limit / registration fail-closed; cache fail-open) |
| RabbitMQ + worker | See [email-and-jobs.md](email-and-jobs.md#celery--rabbitmq) |
| Beat | Expired sessions are not purged on a schedule (manual purge still works) |
| Mailpit (or another SMTP) | OTP/welcome/export mail is not visible locally |
