# Domain service conventions

Each domain package owns a `service.py` module. Routers and dependencies call
module functions and pass the request-scoped `UnitOfWork`.

Public functions have no leading underscore and return domain schemas or small
domain values. Private helpers use a leading underscore and may return ORM
models needed within the module.

Examples:

- `auth.service.login(uow, ...)` returns access, refresh, and device values.
- `auth.service.get_user_from_token(uow, token)` returns `UserRead`.
- `tasks.service.create(uow, payload, workspace_id)` returns `TaskRead` values.
- `workspace_members.service.get_role(uow, ...)` supports RBAC.

Services query through `uow.session`. There is no repository layer and no
service dependency factory.
