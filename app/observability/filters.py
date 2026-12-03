"""Logging filters attached to handlers."""

from enum import StrEnum
import logging

from app.core.request_context import request_id_ctx


class LogCategory(StrEnum):
    HTTP = "http"
    DOMAIN = "domain"
    INFRA = "infra"
    OPS = "ops"


# Logger-name prefixes -> envelope category. Longest match wins via walk-up.
_PACKAGE_CATEGORY: dict[str, LogCategory] = {
    "app.auth": LogCategory.DOMAIN,
    "app.tasks": LogCategory.DOMAIN,
    "app.users": LogCategory.DOMAIN,
    "app.workspace_members": LogCategory.DOMAIN,
    "app.workspaces": LogCategory.DOMAIN,
    "app.auth.jobs": LogCategory.OPS,
    "app.tasks.jobs": LogCategory.OPS,
    "app.users.jobs": LogCategory.OPS,
    "app.infrastructure": LogCategory.INFRA,
    "app.rate_limit": LogCategory.HTTP,
    "app.middleware": LogCategory.HTTP,
    "app.exceptions": LogCategory.HTTP,
    "app.main": LogCategory.OPS,
}


def _category(name: str) -> LogCategory:
    while name:
        if name in _PACKAGE_CATEGORY:
            return _PACKAGE_CATEGORY[name]
        name = name.rpartition(".")[0]
    return LogCategory.OPS


class CategoryFilter(logging.Filter):
    """Attach envelope category from the logger name onto each log record."""

    def filter(self, record: logging.LogRecord) -> bool:
        record.category = _category(record.name)
        return True


class RequestIdFilter(logging.Filter):
    """Attach the current request id onto each log record."""

    # filters run before formatters
    def filter(self, record: logging.LogRecord) -> bool:
        # get request_id associated with the current async task (coroutine)
        record.request_id = request_id_ctx.get()
        return True
