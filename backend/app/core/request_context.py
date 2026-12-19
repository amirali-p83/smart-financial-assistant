"""Per-request context (request id) shared by middleware, error handlers and logging."""

from contextvars import ContextVar

request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)
