"""Request-scoped contextvars for request id and actor id.

Default "-" is a placeholder for log fields when no request or actor is bound.
"""

from contextvars import ContextVar

request_id_ctx: ContextVar[str] = ContextVar("request_id", default="-")
current_user_id_ctx: ContextVar[str] = ContextVar("current_user_id", default="-")
