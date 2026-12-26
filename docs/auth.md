# Auth

Access stays in the JSON body as Bearer. Refresh and device identity are HttpOnly cookies. Registration is a two-step Redis OTP ticket; envelope shapes are in [api-responses.md](api-responses.md).

## Client credentials

| Credential | Where | How the client sends it |
|------------|-------|-------------------------|
| Access | JSON (`access_token`, `token_type: bearer`) | `Authorization: Bearer <access_token>` |
| Refresh | HttpOnly cookie (`refresh_token`) | Cookie-aware requests; not in JSON |
| Device id | HttpOnly cookie (`device_id`) | Sent on **login** only; server mints when absent |

Login and refresh bodies include only the access token. Cookies are `HttpOnly`, `SameSite=Lax`, `Path=/` (`Secure` outside local development).

| Cookie | Lifetime | Cleared on logout? |
|--------|----------|--------------------|
| `refresh_token` | `refresh_token_expire_minutes` | Yes |
| `device_id` | ~400 days (`device_id_cookie_max_age_seconds`) | No (install identity survives logout) |

## Session endpoints

- `POST /auth/login` - body `{"email", "password"}`; access JSON + sets refresh + sets/echoes `device_id`. If `device_id` is present, any existing session for that device is replaced. Stores `user_agent` and client IP on the new session (not updated on refresh).
- `POST /auth/refresh` - refresh cookie only (`device_id` ignored); rotates refresh; returns new access JSON.
- `POST /auth/logout` - refresh cookie; delete this session; clear refresh (204); keep `device_id`.
- `DELETE /auth/sessions` - refresh cookie; delete **other** sessions; keep current session and refresh (204); keep `device_id`.
- `GET /auth/sessions` - Bearer access; list live sessions. `is_current` is true when the `device_id` cookie matches that row.
- `DELETE /auth/sessions/{id}` - Bearer access; delete one of the caller's sessions (404 if missing/other user). Clears refresh when the deleted row is the current device.

Missing or invalid refresh cookie on cookie-auth routes → `401` (`Could not validate credentials`).

## Role of `device_id`

- Same install logging in again replaces that install's session so the old refresh stops working.
- Refresh and logout validate the refresh cookie alone. A missing or wrong `device_id` does not fail refresh.
- Two installs (no shared device cookie) can hold two live sessions for the same user.

## Session lifecycle

- A `client_sessions` row exists only while the session is live (`UNIQUE(device_id)`).
- Logout, delete-all / delete-one, refresh-token reuse, expiry, and inactive-user checks **delete** the session (CASCADE refresh tokens). No soft-revoke.
- At most `max_client_sessions_per_user` live sessions per user (default 15). After same-device replace on login, least-recently-refreshed sessions are deleted to make room.
- Idle expired sessions are removed by Celery Beat (`taskman.purge_expired_client_sessions` on `SESSION_PURGE_INTERVAL_SECONDS`) or `just purge-expired-sessions`. See [email-and-jobs.md](email-and-jobs.md).
- UA/IP live only while the session row exists.

## Browser / SPA notes

- Keep the access token in `localStorage`; do not put refresh or `device_id` in there.
- Non-browser clients are expected to keep the access token in their own session or environment.
- Same-origin requests send cookies by default.
- Cross-origin callers need credentialed fetches and CORS that allows credentials (not configured in this note).

Do not expect `refresh_token` or `device_id` fields in OpenAPI response bodies for login/refresh.

## Email OTP registration

`POST /auth/register` mints a short-lived Redis ticket, emails a one-time code, and returns **202** `OperationResponse` (`pending`) with ticket `data`. `POST /auth/register/verify` checks the OTP, creates the user, and returns **201** `OperationResponse` (`completed`) with `UserRead` in `data`.

| Before | After |
|--------|--------|
| `POST /auth/register` → **201** + user | `POST /auth/register` → **202** + pending ticket |
| User row on register | User row only after successful verify |

Clients must call `/auth/register/verify` with `{ "registration_id", "otp" }` before login.

### Start - `POST /auth/register`

Body: `{ "email", "password" }`.

| Status | When |
|--------|------|
| **202** | Ticket created; `OperationResponse[RegistrationPendingData]` (`pending`, `data.registration_id`) |
| **422** | Email domain not in `ALLOWED_EMAIL_DOMAINS` when that list is non-empty |
| **409** | Email already registered |
| **503** | Registration Redis unavailable, or OTP `.delay` cannot publish |
| **429** | `auth.register` rate limit |

Domain allowlist is checked on `UserCreate` (HTTP → **422**) and again in `start_registration` for non-HTTP callers (**400**). Verify does not re-check the domain.

No `users` row yet. OTP mail is enqueued after the ticket is written ([email-and-jobs.md](email-and-jobs.md)). If publish fails, the ticket is not cleared; TTL expires the orphan.

### Verify - `POST /auth/register/verify`

Body: `{ "registration_id", "otp" }` (`otp` length = `REGISTRATION_OTP_LENGTH`).

| Status | When |
|--------|------|
| **201** | User created; `OperationResponse[UserRead]` (`completed`). Welcome enqueue is best-effort |
| **400** | Unknown/expired ticket, bad OTP, or attempts exhausted |
| **409** | Email taken on create race (ticket cleared) |
| **503** | Registration Redis unavailable |
| **429** | `auth.register.verify` rate limit |

Bad OTP increments `attempts`. When attempts hit `REGISTRATION_OTP_MAX_ATTEMPTS`, the ticket is deleted and the client must start again.

### Redis ticket

Registration client: `REDIS_REGISTRATION_URL` (index `/2`).

| Item | Value |
|------|--------|
| Key | `register:pending:{registration_id}` |
| Type | Hash |
| Fields | `email`, `hashed_password`, `otp_hash`, `attempts` |
| TTL | `REGISTRATION_OTP_TTL_SECONDS` (default 600) |

Passwords use argon; OTPs are SHA-256 digests. Plain OTP is only in the email.

### Env knobs

| Variable | Purpose | Default |
|----------|---------|---------|
| `ALLOWED_EMAIL_DOMAINS` | JSON array of allowed domains; `[]` = allow any valid email | `[]` |
| `REGISTRATION_OTP_TTL_SECONDS` | Ticket TTL | `600` |
| `REGISTRATION_OTP_LENGTH` | Digit count | `6` |
| `REGISTRATION_OTP_MAX_ATTEMPTS` | Wrong-OTP budget before clear | `5` |

Also needs `REDIS_REGISTRATION_URL` and email settings from [email-and-jobs.md](email-and-jobs.md).

### Local Mailpit walkthrough

With the host stack and Mailpit running ([local-development.md](local-development.md), [email-and-jobs.md](email-and-jobs.md#local-mailpit)):

1. `POST /auth/register` → **202** + `data.registration_id`.
2. Open the Mailpit UI; copy the OTP digits.
3. `POST /auth/register/verify` → **201** + user in `data`.
4. `POST /auth/login` → **200**.
