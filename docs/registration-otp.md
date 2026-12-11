# Email OTP registration

Registration is a **two-step ticket flow**. `POST /auth/register` no longer creates a user; it mints a short-lived Redis ticket, emails a one-time code, and returns **202** `OperationResponse` (`pending`) with ticket `data`. `POST /auth/register/verify` checks the OTP, creates the user, and returns **201** `OperationResponse` (`completed`) with `UserRead` in `data`. Envelope shapes: [api-responses.md](api-responses.md).

## Breaking change

| Before | After |
|--------|--------|
| `POST /auth/register` → **201** + user | `POST /auth/register` → **202** + `OperationResponse` (`pending`, ticket in `data`) |
| User row on register | User row only after successful verify |

Clients must call `/auth/register/verify` with `{ "registration_id", "otp" }` before login.

## HTTP contract

### Start - `POST /auth/register`

Body: `{ "email", "password" }` (same as before).

| Status | When |
|--------|------|
| **202** | Ticket created; body `OperationResponse[RegistrationPendingData]` (`status=pending`, required `message`, `data.registration_id`) |
| **422** | Email domain not in `ALLOWED_EMAIL_DOMAINS` when that list is non-empty (Pydantic on `UserCreate`; validation `detail` array) |
| **409** | Email already registered |
| **503** | Registration Redis unavailable, or OTP `.delay` cannot publish (`Service temporarily unavailable`) |
| **429** | `auth.register` rate limit |

Domain allowlist is checked on `UserCreate` (HTTP → **422**) and again in `start_registration` via `_assert_email_domain_allowed` (**400** `InvalidEmailDomainError`) for non-HTTP callers. Verify uses the ticket email as-is and does not re-check the domain.

Also update playbook extras? Skip.

Update Extras in playbook - user didn't ask.

Suggested commits - maybe two: feat/fix for dual validation + docs.

Actually this is a behavior change for HTTP (400 → 422), so:
```
feat: validate signup email domains on UserCreate
docs: note registration allowlist returns 422 over HTTP
```
Or one commit. Prefer one focused or two. The code + test + docs together tell one story.

```
feat: validate signup email domain on UserCreate and keep service assert
```

docs change is part of it - could be one feat that includes docs, or docs separate. commit-messages: feat for user-facing. docs for docs only. Split:

1. feat: validate signup email domains in UserCreate schema
2. docs: document registration allowlist as 422 over HTTP

Or single feat with docs included is common for small API contract updates.

I'll suggest two or one - one is fine for this small change.

No `users` row yet. OTP mail is enqueued on Celery after the ticket is written (see [email.md](email.md#background-jobs-celery--rabbitmq)). If publish fails, the ticket is **not** cleared; TTL expires the orphan.

### Verify - `POST /auth/register/verify`

Body: `{ "registration_id": "<uuid>", "otp": "<digits>" }` (`otp` length = `REGISTRATION_OTP_LENGTH`).

| Status | When |
|--------|------|
| **201** | User created; body `OperationResponse[UserRead]` (`status=completed`, required `message`, `data` = user). Welcome enqueue is best-effort; broker failure does not change status |
| **400** | Unknown/expired ticket, bad OTP, or attempts exhausted |
| **409** | Email taken on create race (ticket cleared) |
| **503** | Registration Redis unavailable (`Service temporarily unavailable`) |
| **429** | `auth.register.verify` rate limit |

Bad OTP increments `attempts`. When `attempts >= REGISTRATION_OTP_MAX_ATTEMPTS` on a later try, the ticket is deleted and the client must start registration again.

## Redis ticket

Uses the registration Redis client (`REDIS_REGISTRATION_URL`, index `/2`).

| Item | Value |
|------|--------|
| Key | `register:pending:{registration_id}` |
| Type | Redis hash |
| Fields | `email`, `hashed_password`, `otp_hash`, `attempts` |
| TTL | `REGISTRATION_OTP_TTL_SECONDS` (default 600) |

Passwords use the normal argon hash; OTPs are SHA-256 digests (same idea as refresh-token hashing). Plain OTP is only in the email.

## Env knobs

| Variable | Purpose | Default |
|----------|---------|---------|
| `ALLOWED_EMAIL_DOMAINS` | JSON array of allowed email domains → `settings.allowed_email_domains` (`frozenset`). `[]` or unset = allow any syntactically valid email. Example: `["gmail.com","googlemail.com"]` | `[]` |
| `REGISTRATION_OTP_TTL_SECONDS` | Ticket TTL | `600` |
| `REGISTRATION_OTP_LENGTH` | Digit count | `6` |
| `REGISTRATION_OTP_MAX_ATTEMPTS` | Wrong-OTP budget before clear | `5` |

Also needs `REDIS_REGISTRATION_URL` (and the other Redis URLs for limits/cache) plus email settings from [email.md](email.md).

## Local Mailpit walkthrough

1. Start Mailpit and Redis; set SMTP as in [email.md](email.md#local-mailpit) (`EMAIL_ENABLED=true`, `EMAIL_PROVIDER=smtp`).
2. `POST /auth/register` with a new email → **202** + `data.registration_id`.
3. Open http://localhost:8025 - subject like `Your Taskman verification code`; copy the digits.
4. `POST /auth/register/verify` with that `registration_id` and OTP → **201** + user in `data`.
5. `POST /auth/login` with JSON `{"email", "password"}` → **200**.
6. Wrong OTP → **400** (`Invalid or expired registration code`); after the attempt cap, next verify → **400** (`Registration attempts exceeded`).

## Layout

| Path | Role |
|------|------|
| `app/api/auth.py` | `/register`, `/register/verify` |
| `app/users/service.py` | `start_registration`, `complete_registration` |
| `app/infrastructure/redis/registration/pending.py` | Hash create/get/clear/`incr_attempt` |
| `app/infrastructure/email/mails.py` | `send_registration_otp_email` |
| `app/infrastructure/email/templates/registration_otp.html` | OTP mail body |
| `app/core/security.py` | Generate / hash / verify OTP |
| `app/rate_limit/dependencies.py` | `auth.register`, `auth.register.verify` |

See also: [email.md](email.md), [rate-limiting.md](rate-limiting.md), [caching.md](caching.md) (summary cache is fail-**open**; this path is fail-**closed**).
