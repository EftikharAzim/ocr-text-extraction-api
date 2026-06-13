"""
Request-scoped context shared across the app without passing values explicitly.

The request-ID middleware in main.py sets `request_id_var` at the start of each
request; the logging filter in logger.py reads it so every log line emitted
while handling that request carries the same correlation ID.
"""
from contextvars import ContextVar

request_id_var: ContextVar[str] = ContextVar("request_id", default="-")
