# Email and background jobs

HTML emails use Jinja2 templates under `app/infrastructure/email/templates/` (shared shell in `base.html`). OTP mail, welcome mail, task export, and expired-session purge run on Celery over RabbitMQ.

## Transport

`send_mail` picks a provider from `EMAIL_PROVIDER` (`smtp` | `resend`):

1. `resend` → Resend HTTPS SDK (`RESEND_API_KEY` required)
2. `smtp` → `smtplib`
   - Both `SMTP_USER` and `SMTP_PASSWORD` set → STARTTLS + login
   - Either empty → plain SMTP (Mailpit and similar)

`RESEND_API_KEY` is a credential, not a transport switch. Prefer Resend on hosts that block outbound SMTP. Prefer Mailpit for local development.

## Local Mailpit

1. Install and run Mailpit (UI http://localhost:8025, SMTP `127.0.0.1:1025`).
2. In `env/.env.development`:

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

3. Restart the API, then exercise registration ([auth.md](auth.md#local-mailpit-walkthrough)).

## Celery + RabbitMQ

The API enqueues with `.delay` and does not wait for the worker (`task_ignore_result`). Celery Beat only publishes scheduled tasks; workers consume. Run exactly one Beat per environment.

| Job | Enqueued from | Publish failure | Celery task | Worker runs |
|-----|---------------|-----------------|-------------|-------------|
| Registration OTP | `start_registration` after Redis ticket | **503**; ticket left for TTL | `taskman.send_registration_otp_email_task` | `send_registration_otp_email` |
| Welcome | `complete_registration` `after_commit` | Log `after_commit_failed`; verify stays **201** | `taskman.send_welcome_email_task` | `send_welcome_email` |
| Task export | `tasks.service.export` | **503** (not **202**) | `taskman.export_workspace_tasks` | `run_tasks_export` |
| Expired sessions | Beat (`SESSION_PURGE_INTERVAL_SECONDS`) | N/A; job logs `client_sessions_purge_failed` | `taskman.purge_expired_client_sessions` | `run_purge_expired_sessions` |

How to run worker and Beat on the host: [local-development.md](local-development.md#5-celery-worker-and-beat). Compose staging/prod already include `rabbitmq` + `worker` + `beat`. Manual purge: `just purge-expired-sessions`.

Registration ticket contract: [auth.md](auth.md#email-otp-registration).

## Welcome email

After a successful verify commit:

1. `complete_registration` queues `after_commit` work.
2. One callback logs `user_registered` in-process.
3. Another calls `send_welcome_email_task.delay(...)` after commit.
4. Commit (and callbacks) run after the path returns and before the response is sent.
5. Worker runs `send_welcome_email` → `send_mail`. Outcome does not change the HTTP response.
6. If `.delay` raises, `after_commit_failed` is logged; verify still returns **201**.

`send_mail` with `EMAIL_ENABLED=false` logs `email_skipped` and returns. Transport failures log `email_send_failed` and do not raise, so registration stays 201. Other errors are not swallowed.

## Task export email

Viewer or higher: `POST /workspaces/{workspace_id}/tasks/export`.

- Successful publish → **202** + `OperationResponse` (`accepted`, `data=null`). See [api-responses.md](api-responses.md).
- Broker down → **503**, not **202**.

Flow:

1. `export_workspace_tasks.delay(...)` with requester email and `actor_id`.
2. On publish ack, HTTP returns **202**; worker may not have finished.
3. Worker opens its own async session + UoW, loads tasks, builds CSV, sends mail off the event loop.
4. Success logs `task_export_sent`; failure after publish logs `task_export_failed` (client already got **202**).

Export does not use `after_commit` (no export state persisted on the request path).

| Item | Value |
|------|--------|
| Subject | `Taskman export [{workspace_id}]` |
| Body | `tasks_export.html` |
| Attachment | `tasks-{workspace_id}.csv` |
| CSV columns | `id`, `title`, `description`, `status`, `due_date`, `assigned_user_id`, `created_at`, `updated_at` |

## Env

| Variable | Purpose |
|----------|---------|
| `EMAIL_ENABLED` | Master switch (`false` in test) |
| `EMAIL_PROVIDER` | `smtp` or `resend` (case-sensitive) |
| `EMAIL_FROM` | From for SMTP when `SMTP_USER` is empty |
| `RESEND_API_KEY` | Required when enabled and provider is `resend` |
| `RESEND_FROM` | Resend from (default `onboarding@resend.dev`) |
| `SMTP_HOST` / `SMTP_PORT` | SMTP endpoint |
| `SMTP_USER` / `SMTP_PASSWORD` | Empty pair skips STARTTLS/login (Mailpit) |
| `SESSION_PURGE_INTERVAL_SECONDS` | Beat interval for session purge (default `3600`) |
| `RABBITMQ_URL` | Celery broker |

Put secrets only in gitignored `env/` or the host secret store. `env-example/` keeps placeholders.

Pytest keeps email off in the test overlay; dedicated tests mock transports.

Log tags: [logging.md](logging.md) (`email_sent`, `email_send_failed`, `email_skipped`, export/purge tags).
