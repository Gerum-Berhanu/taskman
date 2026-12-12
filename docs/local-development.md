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

## 1. Clone and install

```bash
git clone https://github.com/Gerum-Berhanu/taskman.git
cd taskman
uv sync
```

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
| `REDIS_CACHE_URL` | Cache client (index `/0`) |
| `REDIS_RATE_LIMIT_URL` | Rate-limit client (index `/1`) |
| `REDIS_REGISTRATION_URL` | Registration tickets (index `/2`) |
| `RABBITMQ_URL` | Celery broker (`amqp://USER:PASSWORD@HOST:PORT//`) |
| `SECRET_KEY` | JWT signing secret (change the template value) |

One Redis process is enough: the three URLs typically share host and port and differ only by DB index (`/0`, `/1`, `/2`).

Mailpit defaults are already in the development template (`EMAIL_PROVIDER=smtp`, `SMTP_HOST` / `SMTP_PORT` for a local catcher). Details: [email-and-jobs.md](email-and-jobs.md#local-mailpit).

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

Authorize in `/docs` with the `access_token` from `POST /auth/login`. Access is Bearer; refresh and `device_id` are cookies. See [auth.md](auth.md).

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

OTP mail, welcome mail, and task export need a worker. Expired session purge needs Beat (or a manual purge). Run **one** Beat per environment.

```bash
uv run celery -A app.infrastructure.messaging.celery_app worker --loglevel=INFO --pool=solo
uv run celery -A app.infrastructure.messaging.celery_app beat --loglevel=INFO
```

Use `--pool=solo` on Windows. On Unix you can omit it if the default pool works for you.

Manual purge without waiting for Beat: `just purge-expired-sessions`. Job list and failure behavior: [email-and-jobs.md](email-and-jobs.md#celery--rabbitmq).

## 6. Optional: Mailpit

For registration OTP, welcome, and export emails:

1. Start Mailpit (UI http://localhost:8025, SMTP on the host/port in your env).
2. Keep `EMAIL_ENABLED=true` and `EMAIL_PROVIDER=smtp` as in the development template.
3. Walk through register → OTP → verify in [auth.md](auth.md#local-mailpit-walkthrough).

## 7. Tests

```bash
just pytest
```

Uses `TASKMAN_ENV=test`. Rate limiting stays off unless a test opts in. You still need Redis up for tests that touch Redis-backed paths.

## What must be up

| Need | Without it |
|------|------------|
| Postgres | Migrations and most API routes fail |
| Redis | App boots, but rate-limit and registration routes return **503**; summary cache falls through to DB ([redis.md](redis.md)) |
| RabbitMQ + worker | Register / export publish failures → **503**; welcome enqueue fails soft ([email-and-jobs.md](email-and-jobs.md)) |
| Beat | Expired sessions are not purged on a schedule (manual purge still works) |
| Mailpit (or another SMTP) | OTP/welcome/export mail is not visible locally |

## Related docs

- [auth.md](auth.md) - cookies, sessions, OTP registration
- [email-and-jobs.md](email-and-jobs.md) - mail transport and Celery jobs
- [redis.md](redis.md) - rate limits and summary cache
