# Conventions

Working agreements for commits, pull requests, and domain services.

## Commit messages

Use short Conventional Commits:

- `feat:` new user-facing capability (API/behavior clients can use)
- `fix:` bug fix
- `refactor:` improve structure or clarity without changing behavior
- `style:` rename or cosmetic consistency only (no behavior or structure change)
- `docs:` documentation only
- `test:` tests only
- `chore:` tooling, scaffold, deps
- `wip:` branch-only progress (green building blocks or unfinished work; not merge material as-is)

**`feat:` vs `wip:`:** Use `feat` only when the capability ships (for example an endpoint works). Schema/repo/helpers with no public behavior yet stay `wip` on the feature branch; squash or rewrite into a real `feat` / `docs` / `test` before `main`.

**`style:` vs `refactor:`:** Use `style:` for renames and surface consistency. Use `refactor:` when you move code, split modules, change layering, or reshape APIs internally, even if behavior stays the same.

Examples:

- `chore: initial project scaffold`
- `feat: add create task endpoint`
- `fix: return 404 when task is missing`
- `refactor: move task routes into APIRouter and DRY 404 handling`
- `style: rename workspace create handler to create_workspace`
- `docs: explain how to run the API`
- `wip: add task status aggregate and summary schema`

Prefer one focused change per commit.

## Pull request descriptions

Keep the body to **What** and **Why**. Skip Test plan for now.

### Title

One line a stranger can skim: verb + subject (+ scope if useful).

Examples: `Add workspace membership repository`, `Rename workspace services for clarity`

### What

The outcome of the branch, not a commit changelog.

- Prefer bullets (one outcome per bullet)
- Name behavior, API shape, or design move
- If a bullet could be pasted from `git log`, drop it

### Why

The problem or goal, not a restatement of What. One short paragraph is usually enough.

### Example

**Title:** `Normalize repositories and split workspace membership`

```markdown
## What
- One persistence idiom across repositories
- Split workspace membership into its own repository and service
- Short CRUD names at the workspace API/service boundary

## Why
The repository layer had grown several parallel styles, and membership lived inside workspace persistence. This branch locks one idiom and a clean membership boundary before more auth work.
```

## Domain services

Package layout under `app/` (domain vs shared, root modules, `internal/`) lives in [app-structure.md](app-structure.md).

Each domain package owns a `service.py`. Routers and dependencies call module functions and pass the request-scoped `UnitOfWork`.

- **Public** functions have no leading underscore and return domain schemas or small domain values.
- **Private** helpers use a leading underscore and may return ORM models needed inside the module.

Examples: `auth.service.login`, `tasks.service.create`, `workspace_members.service.get_role`.

Services query through `uow.session`. There is no repository layer and no service dependency factory.
