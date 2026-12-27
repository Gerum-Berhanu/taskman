# App structure

How code is organized under `app/`.

## Taxonomy

Everything under `app/` is either a **domain** or **shared**, except `main.py` (app entrypoint).

Domains and shared may be a package or a single module. Domains as a single file are rare.

## Shared

Flexible internal layout when the structure is justified.
Examples: `core/`, `infrastructure/`, `middleware/`, `observability/`, `rate_limit/`,
and top-level modules such as `schemas.py`, `exceptions.py`, `models.py`.

Shared packages may use domain-like filenames (e.g. `dependencies.py`) when that fits;
that does not make them domains.

## Domains

Product packages: `auth`, `users`, `tasks`, `workspaces`, `workspace_members`, ...

### Root modules (optional, fixed names only)

Only these Python modules may sit directly under `app/<domain>/`:

- `dependencies`
- `exceptions`
- `jobs`
- `models`
- `router`
- `schemas`
- `service`

No other root modules. No subfolders except `internal/`.

### `internal/`

Domain-specific code that is not one of the root modules lives under `app/<domain>/internal/`.

Each module there is one named concern (e.g. `passwords.py`, `refresh_tokens.py`,
`summary_cache.py`). Do not add catch-all modules (`utils.py`, `helpers.py`, `misc.py`).
If a helper does not belong in an existing concern module, add a new one.

### Cross-domain imports

- **Public surface:** other domains may import `service`, `schemas`, `exceptions`, and `dependencies`.
- **Private internals:** do not import another domain's `models` or `internal/`.

## Domain services

Service API shape (public vs private, UnitOfWork) lives in [conventions.md](standards/conventions.md).
