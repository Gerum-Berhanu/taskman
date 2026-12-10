# Email (Resend / SMTP + Jinja HTML)

Taskman sends HTML emails. Bodies are Jinja2 templates under `app/infrastructure/email/templates/`, with shared layout and CSS in `base.html`.

Transport is chosen in `send_mail` from `EMAIL_PROVIDER` via a small provider registry (`smtp` | `resend`):

1. `EMAIL_PROVIDER=resend` -> **Resend HTTPS** (official `resend` Python SDK; requires `RESEND_API_KEY`)
2. `EMAIL_PROVIDER=smtp` -> **SMTP** (`smtplib`)
   - If `SMTP_USER` and `SMTP_PASSWORD` are both set -> STARTTLS + login (Gmail, etc.)
   - If either is empty -> plain SMTP (local catchers like **Mailpit**)

`RESEND_API_KEY` is a Resend credential, not a transport switch. Use Resend on hosts that block outbound SMTP (e.g. Render free web services). For local development, prefer Mailpit over a real mailbox.

## Local Mailpit

[Mailpit](https://mailpit.axllent.org/) catches outbound SMTP and shows messages in a UI. No code changes beyond `EMAIL_PROVIDER=smtp` and empty SMTP credentials.

1. Install (Windows): `winget install axllent.mailpit` (or use the binary you already have).
2. Run: `mailpit` - UI at http://localhost:8025, SMTP at `127.0.0.1:1025`.
3. In `env/.env.development`:

```env
EMAIL_ENABLED=true
EMAIL_FROM=taskman@localhost
EMAIL_PROVIDER=smtp
RESEND_API_KEY=
SMTP_HOST=127.0.0.1
SMTP_PORT=1025
SMTP_USER=
SMTP_PASSWORD=
```

4. Restart the API, then exercise registration OTP (see [registration-otp.md](registration-otp.md#local-mailpit-walkthrough)): start -> OTP in UI -> verify -> welcome mail after verify.

A version-check timeout from `mailpit version` is harmless; the server still runs.

## Background jobs (Celery + RabbitMQ)

OTP mail, welcome mail, and task export are **enqueued** with Celery (`.delay`) onto RabbitMQ. A separate **Celery worker** process runs the job and calls the existing mail/export helpers. The API does not wait for the worker to finish (`task_ignore_result` / fire-and-forget). **Celery Beat** is a separate process that only publishes scheduled tasks (expired session purge); workers consume them. Run exactly one Beat per environment.

| Job | Enqueued from | Publish failure | Celery task | Worker runs |
|-----|---------------|-----------------|-------------|-------------|
| Registration OTP | `users.service.start_registration` after Redis ticket | **503** (`Service temporarily unavailable`); ticket left for TTL | `taskman.send_registration_otp_email_task` | `send_registration_otp_email` |
| Welcome | `users.service.complete_registration` `after_commit` | Log `after_commit_failed`; verify stays **201** | `taskman.send_welcome_email_task` | `send_welcome_email` |
| Task export | `tasks.service.export` | **503** (not **202**) | `taskman.export_workspace_tasks` | `run_tasks_export` (via sync->async bridge) |
| Expired sessions | Celery Beat (`SESSION_PURGE_INTERVAL_SECONDS`) | N/A (scheduler); job logs `client_sessions_purge_failed` | `taskman.purge_expired_client_sessions` | `run_purge_expired_sessions` |

Local host: run RabbitMQ, then `celery -A app.infrastructure.messaging.celery_app worker` (on Windows prefer `--pool=solo`) and `celery -A app.infrastructure.messaging.celery_app beat` in separate terminals. Compose staging/prod include `rabbitmq` + `worker` + `beat` (see README). Manual purge without waiting for Beat: `just purge-expired-sessions`.

## Registration OTP email

`POST /auth/register` enqueues OTP mail after the Redis ticket is written (**202**). Full ticket flow, Redis key, and env knobs: [registration-otp.md](registration-otp.md).

## Welcome email

After a successful `POST /auth/register/verify` commit, Taskman enqueues a welcome email (still only inside `UnitOfWork.after_commit`).

### Flow

1. `users.service.complete_registration` creates the user and queues work with `UnitOfWork.after_commit`.
2. One callback logs `user_registered` in-process via `logger.info(..., after_commit=uow)` (not on the broker).
3. Another calls `send_welcome_email_task.delay(...)` so Celery publishes to RabbitMQ after a successful commit.
4. Session / UoW use `scope="function"`, so commit (and those `after_commit` callbacks) run after the path function returns and **before** the response is sent.
5. A Celery worker later runs `send_welcome_email` -> `send_mail`. Job outcome does not climb back on the HTTP response.
6. If welcome `.delay` raises (broker down), `UnitOfWork.commit` logs `after_commit_failed` and continues; verify still returns **201**.

`send_mail` is the transport control point: if `EMAIL_ENABLED=false` it logs `email_skipped` and returns; on transport failure (`smtplib.SMTPException`, `OSError`, `TimeoutError`, `resend.exceptions.ResendError`) it logs `email_send_failed` and returns without raising so registration stays 201. Non-transport errors are not swallowed.

## Task export email

A workspace **viewer** (or higher) calls `POST /workspaces/{workspace_id}/tasks/export`. On successful publish the API responds with **202 Accepted** and an `OperationResponse` body (`status=accepted`, required `message`, `data=null`). See [api-responses.md](api-responses.md). If `.delay` cannot publish (broker down), the API returns **503** (`Service temporarily unavailable`) instead of **202**. Heavy work runs on a Celery worker only after a successful enqueue.

### Flow

1. `tasks.service.export` calls `export_workspace_tasks.delay(...)` with the requester's email and `actor_id` from request context (stringify `workspace_id` for the broker). Broker/publish errors map to `ServiceUnavailableError`.
2. On publish ack, the HTTP response is **202** + operation envelope; the worker has not necessarily finished.
3. The worker runs `run_tasks_export`, which opens its **own** async session + `UnitOfWork` (never the request-scoped UoW), loads all tasks in the workspace, builds CSV via `tasks_to_csv`, then calls `send_tasks_export_email` inside `asyncio.to_thread` so the sync mailer stays off the event loop.
4. On success the worker logs `task_export_sent`. Any load/CSV/worker failure after a successful publish logs `task_export_failed` with traceback; the client already got **202** (worker fail-soft).

Unlike welcome mail, export does not use `after_commit` - the request path does not persist export state.

### Message shape

| Item | Value |
|------|--------|
| Subject | `Taskman export [{workspace_id}]` |
| Body | HTML from `tasks_export.html` (extends `base.html`) |
| Attachment | `tasks-{workspace_id}.csv` (`text/csv`) |
| CSV columns | `id`, `title`, `description`, `status`, `due_date`, `assigned_user_id`, `created_at`, `updated_at` (ISO datetimes, empty cells for nulls) |

Transport behavior (`EMAIL_ENABLED`, `email_sent`, `email_send_failed`, `email_skipped`) is unchanged and lives in `send_mail`.

## Layout

| Path | Role |
|------|------|
| `app/core/config.py` | `EMAIL_*` / `RESEND_*` / `SMTP_*` settings (`EMAIL_PROVIDER`) |
| `app/infrastructure/email/mails.py` | `send_mail` router + Jinja helpers (`email_enabled` + registry lookup + transport logs) |
| `app/infrastructure/email/providers/registry.py` | `EmailProvider` -> `send_via_*` map |
| `app/infrastructure/email/providers/smtp.py` | Pure SMTP transport (raises on failure) |
| `app/infrastructure/email/providers/resend.py` | Sync Resend SDK send |
| `app/infrastructure/email/templates/base.html` | Shared HTML shell and internal CSS |
| `app/infrastructure/email/templates/welcome.html` | Welcome body (`{% extends "base.html" %}`) |
| `app/infrastructure/email/templates/registration_otp.html` | Registration OTP body |
| `app/infrastructure/email/templates/tasks_export.html` | Export body (`{% extends "base.html" %}`) |
| `app/tasks/jobs.py` | CSV builder, export job body, and stable Celery task |
| `app/auth/jobs.py` | Expired session purge body and stable Celery task |
| `app/users/jobs.py` | Registration and welcome email Celery tasks |
| `app/infrastructure/messaging/celery_app.py` | Celery app and Beat schedule |
| `app/users/service.py` | OTP `.delay`; welcome `.delay` in `after_commit` |
| `app/tasks/service.py` | Export `.delay` |
| `app/tasks/router.py` | `POST .../tasks/export` -> 202 `OperationResponse` (`accepted`) |

## Env

| Variable | Purpose |
|----------|---------|
| `EMAIL_ENABLED` | Master switch for all sends (`false` in test). Enforced in `send_mail`. |
| `EMAIL_PROVIDER` | Transport: `smtp` or `resend` (case-sensitive). Resolved via the registry in `send_mail`. |
| `EMAIL_FROM` | From address for SMTP sends (required when `SMTP_USER` is empty) |
| `RESEND_API_KEY` | Resend API credential (required when `EMAIL_ENABLED` and `EMAIL_PROVIDER=resend`) |
| `RESEND_FROM` | From address for Resend (default `onboarding@resend.dev`) |
| `SMTP_HOST` | SMTP host (e.g. `127.0.0.1` for Mailpit, `smtp.gmail.com` for Gmail); used when `EMAIL_PROVIDER=smtp` |
| `SMTP_PORT` | SMTP port (`1025` Mailpit, `587` typical STARTTLS) |
| `SMTP_USER` | SMTP username; empty with password -> skip STARTTLS/login (Mailpit) |
| `SMTP_PASSWORD` | SMTP password / Gmail App Password; empty with user -> skip STARTTLS/login |
| `SESSION_PURGE_INTERVAL_SECONDS` | Celery Beat interval for expired session purge (default `3600`) |
| `RABBITMQ_URL` | Celery broker for workers and Beat |

On Render free: set `EMAIL_ENABLED=true`, `EMAIL_PROVIDER=resend`, and a real `RESEND_API_KEY`. Resend uses `RESEND_FROM` (defaults to `onboarding@resend.dev`). SMTP vars can stay unset.

Local Mailpit: set `EMAIL_PROVIDER=smtp` and use the SMTP block in [Local Mailpit](#local-mailpit). `RESEND_API_KEY` may be empty.

Put real secrets only in local `env/.env.*` (gitignored) or the host's secret store. `env-example/` keeps placeholders.

## Tests

Pytest keeps email off in the test overlay. Dedicated tests mock SMTP / Resend / the welcome helper so CI never hits a real mailbox.

See also: [log-events.md](log-events.md) (`email_sent`, `email_send_failed`, `email_skipped`).
