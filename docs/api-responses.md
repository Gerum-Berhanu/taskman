# Taskman API Response Contract

API-wide standard for HTTP response bodies. Clients branch on status first, then parse by category.

Shared types live in `app/schemas.py` (`OperationStatus`, `OperationResponse`). Domain request/response models stay under `app/<domain>/schemas.py`.

---

### 1. Core Design Principles

* **HTTP status codes drive client branching:** Clients determine success (`2xx`) versus failure (`4xx`/`5xx`) from the HTTP status code first, then parse the body according to the endpoint's category.
* **No global success envelope:** Standard CRUD endpoints return bare Pydantic resource models or arrays rather than wrapping everything in a redundant `{"success": true, "data": ...}` envelope.
* **Strict semantic separation:**
  * `detail` is reserved exclusively for errors (`4xx`/`5xx`). Never put success copy in `detail`.
  * `message` is required human-readable context inside `OperationResponse` only.
  * `OperationStatus` tracks the application workflow state (`pending`, `accepted`, `queued`, `completed`). HTTP `202` vs `200` tracks transport-level acceptance vs synchronous completion.
* **Two deliberate error shapes:** Domain and framework `HTTPException` errors use a string `detail`. Request validation (`422`) uses FastAPI's default array `detail`. Do not collapse validation back into a single string.

---

### 2. Response Categories & Fixed Shapes

| Category | HTTP Status | Response Body Shape | When to Use |
| --- | --- | --- | --- |
| **Single Resource** | `200`, `201` | Bare resource model (e.g. `TaskRead`, `UserRead`) | Fetching, creating, or updating a single entity. |
| **Collection** | `200`, `201` | Bare array (e.g. `list[TaskRead]`) | Listing entities, or creating many entities when the body is only the resulting resources (e.g. bulk task create). No operation metadata. |
| **Operation** | `200`, `202` | `OperationResponse[T]` | Non-CRUD workflows and state transitions (e.g. registration start/verify, fire-and-forget or queued jobs). Use when the client needs workflow `status` / `message` / typed `data`, not merely a resource. |
| **Auth Token** | `200` | `AccessTokenResponse` | Issuing JWT access tokens (login, refresh). Refresh/device ids stay in HttpOnly cookies, not this body. |
| **No Content** | `204` | Empty body | Deletions or session revocations where no response payload is needed. |
| **HTTP Error** | `4xx`, `5xx` (except `422`) | `{"detail": "<string>"}` | Auth failures, missing resources (`404`), permission errors (`403`), business rule conflicts (`409`), rate limits (`429`), etc. Optional response headers are allowed without changing the JSON shape (e.g. `Retry-After` on `429`). |
| **Validation Error** | `422` | `{"detail": [ { "type", "loc", "msg", "input", ... } ]}` | FastAPI / Pydantic request validation failures. Second error format by design; keep the framework default list of error objects. |

**Not Operation:** bulk create that returns only created resources stays **Collection** (`201` + `list[...]`). Reserve **Operation** for workflows that expose `OperationStatus` (required `message`, optional typed `data`). Bulk task create is Collection; task export is Operation (`accepted`).

---

### 3. Standardized Envelope & Token Models

#### `OperationStatus` & `OperationResponse[T]`

Used across all Operation endpoints. `T` must be a typed Pydantic schema (e.g. a registration ticket payload, `UserRead` after verify) or `None` when no extra payload is returned. Never an untyped `dict`.

```python
from enum import StrEnum
from pydantic import BaseModel


class OperationStatus(StrEnum):
    PENDING = "pending"      # Waiting on user or external action (e.g. email verification)
    ACCEPTED = "accepted"    # Fire-and-forget background trigger with no trackable job id
    QUEUED = "queued"        # Enqueued with a trackable job id (reserved until such a resource exists)
    COMPLETED = "completed"  # Finished synchronously during the request (e.g. register verify)


class OperationResponse[T](BaseModel):
    status: OperationStatus
    message: str
    data: T | None = None
```

**Status usage notes:**

* Every operation response must include a non-empty human `message`.
* Prefer **`accepted`** (`202`) for fire-and-forget work with no client-visible job id (current task export).
* Use **`queued`** only when `data` carries a typed job reference the client can poll or track. Do not invent a fake id to justify `queued`.
* Registration start: **`pending`** (`202`) with typed ticket fields in `data` (`RegistrationPendingData`).
* Registration verify: **`completed`** (`201`) with `data` as the created user resource (`UserRead`). Do not return a bare resource that also carries success `detail`.

#### `AccessTokenResponse`

Kept separate from `OperationResponse` so the JSON body stays a normal JWT Bearer access-token response (compatible with common clients and FastAPI Swagger Authorize). This API uses HTTP Bearer access tokens plus cookie-based refresh; it is not an OAuth2 password-grant surface.

```python
class AccessTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
```

---

### 4. Datetime / UTC

All public request and response datetime fields are timezone-aware UTC.

* Clients must send RFC 3339 datetimes with an offset (`Z` preferred), e.g. `2026-06-01T12:00:00Z` or `2026-06-01T15:00:00+03:00`.
* Naive datetimes (no offset) are rejected with **422**.
* The server accepts any offset and normalizes to UTC (`+00:00` / `Z`) via `UtcDatetime` in `app/core/timeutils.py` (ORM columns use the related `UTCDateTime` type).

---

### 5. Field descriptions in OpenAPI

Describe a schema field only when the name and type leave real ambiguity (format, side effects, omit vs null, workflow meaning). Do not restate obvious identifiers. Field-level copy lives on the Pydantic models / OpenAPI schema; this doc stays the home for shared response and wire conventions.
