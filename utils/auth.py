"""
Optional API-key authentication.

If settings.API_KEYS is empty (the default), authentication is disabled and
all requests pass — the public demo keeps working. Set API_KEYS to a
comma-separated list (e.g. `API_KEYS=key-abc,key-def`) to require an
`X-API-Key` header on all extraction endpoints.

Per-key usage counts are kept in memory and exposed via GET /metrics
(keys are truncated so the metrics endpoint never leaks full credentials).
"""
import threading
from collections import defaultdict

from fastapi import HTTPException, Security
from fastapi.security import APIKeyHeader

from config.settings import settings
from logger import logger

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)

_usage_lock = threading.Lock()
_usage_by_key = defaultdict(int)


async def require_api_key(api_key: str = Security(api_key_header)) -> str:
    """
    FastAPI dependency enforcing the API key when keys are configured.

    Returns the caller's key ("anonymous" when auth is disabled).
    """
    valid_keys = settings.api_key_set
    if not valid_keys:
        return "anonymous"

    if not api_key:
        raise HTTPException(
            status_code=401,
            detail={
                "success": False,
                "error_message": "Missing API key. Provide it in the X-API-Key header.",
                "error_code": "MISSING_API_KEY",
            },
        )

    if api_key not in valid_keys:
        logger.warning("Rejected request with invalid API key")
        raise HTTPException(
            status_code=401,
            detail={
                "success": False,
                "error_message": "Invalid API key.",
                "error_code": "INVALID_API_KEY",
            },
        )

    with _usage_lock:
        _usage_by_key[api_key] += 1
    return api_key


def usage_snapshot() -> dict:
    """Per-key request counts with truncated key names (safe to expose)."""
    with _usage_lock:
        return {f"{key[:4]}…": count for key, count in _usage_by_key.items()}


def reset_usage() -> None:
    """Reset usage counters (used by tests)."""
    with _usage_lock:
        _usage_by_key.clear()
