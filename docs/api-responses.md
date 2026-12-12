# API response contract

API-wide standard for HTTP response bodies. Clients branch on status first, then parse by category.

Shared types live in `app/schemas.py` (`OperationStatus`, `OperationResponse`). Domain request/response models stay under `app/<domain>/schemas.py`.

## Design principles

- **HTTP status drives branching:** Success is `2xx`; failure is `4xx`/`5xx`. Parse the body only after that.
- **No global success envelope:** CRUD returns bare resource models or arrays, not `{"success": true, "data": ...}`.
- **Strict field roles:**
  - `detail` is for errors only (`4xx`/`5xx`). Never put success copy in `detail`.
  - `message` is required human context inside `OperationResponse` only.
  - `OperationStatus` is workflow state (`pending`, `accepted`, `queued`, `completed`). HTTP `202` vs `200` is transport acceptance vs synchronous completion.
- **Two error shapes:** Domain and framework `HTTPException` use a string `detail`. Validation (`422`) keeps FastAPI's default array `detail`. Do not collapse validation into a single string.

## Categories

| Category | HTTP | Body | When |
| --- | --- | --- | --- |
| **Single resource** | `200`, `201` | Bare resource (e.g. `TaskRead`) | Fetch, create, or update one entity |
| **Collection** | `200`, `201` | Bare array (e.g. `list[TaskRead]`) | List, or create many when the body is only the resulting resources (bulk task create). No operation metadata |
| **Operation** | `200`, `202` | `OperationResponse[T]` | Non-CRUD workflows (registration, queued/fire-and-forget jobs) when the client needs `status` / `message` / typed `data` |
| **Auth token** | `200` | `AccessTokenResponse` | Login/refresh access JWT. Refresh/device stay in cookies |
| **No content** | `204` | Empty | Deletions or session revocations with no payload |
| **HTTP error** | `4xx`/`5xx` (except `422`) | `{"detail": "<string>"}` | Auth, 404, 403, 409, 429, etc. Headers allowed (e.g. `Retry-After` on `429`) |
| **Validation error** | `422` | `{"detail": [ { "type", "loc", "msg", "input", ... } ]}` | FastAPI/Pydantic validation. Second error format by design |

Bulk create that returns only resources stays **Collection**. Reserve **Operation** for workflows that expose `OperationStatus`. Task export is Operation (`accepted`).

## Envelope and token models

### `OperationStatus` and `OperationResponse[T]`

`T` must be a typed Pydantic schema or `None`. Never an untyped `dict`.

```python
from enum import StrEnum
from pydantic import BaseModel


class OperationStatus(StrEnum):
    PENDING = "pending"      # Waiting on user or external action
    ACCEPTED = "accepted"    # Fire-and-forget; no trackable job id
    QUEUED = "queued"        # Enqueued with a trackable job id (reserved until such a resource exists)
    COMPLETED = "completed"  # Finished synchronously in the request


class OperationResponse[T](BaseModel):
    status: OperationStatus
    message: str
    data: T | None = None
```

- Every operation response needs a non-empty `message`.
- Prefer **`accepted`** (`202`) for fire-and-forget work with no client-visible job id (current task export).
- Use **`queued`** only when `data` carries a typed job reference. Do not invent a fake id.
- Registration start: **`pending`** (`202`) with ticket fields in `data`.
- Registration verify: **`completed`** (`201`) with `UserRead` in `data`.

### `AccessTokenResponse`

Separate from `OperationResponse` so the body stays a normal Bearer access-token response (Swagger Authorize friendly). Access is Bearer; refresh is cookie-based. This is not an OAuth2 password-grant surface.

```python
class AccessTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
```

## Datetime / UTC

All public request and response datetime fields are timezone-aware UTC.

- Clients send RFC 3339 with an offset (`Z` preferred).
- Naive datetimes are rejected with **422**.
- The server accepts any offset and normalizes to UTC via `UtcDatetime` in `app/core/timeutils.py` (ORM uses related `UTCDateTime`).

## OpenAPI field descriptions

Describe a schema field only when name and type leave real ambiguity (format, side effects, omit vs null, workflow meaning). Field-level copy lives on the Pydantic models. This doc is the home for shared response and wire conventions.
