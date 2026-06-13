"""
Lightweight in-process metrics.

Counters live in module state and are exposed via GET /metrics. They are
per-instance and reset on restart — good enough for a single Cloud Run
instance; swap for Prometheus/Cloud Monitoring if this ever runs multi-instance.
"""
import threading
import time
from collections import defaultdict

_lock = threading.Lock()
_started_at = time.time()

_requests_total = 0
_requests_by_endpoint = defaultdict(int)
_responses_by_status = defaultdict(int)
_latency_sum_ms = 0.0
_latency_count = 0
_cache_hits = 0
_cache_misses = 0


def record_request(endpoint: str, status_code: int, duration_ms: float) -> None:
    global _requests_total, _latency_sum_ms, _latency_count
    with _lock:
        _requests_total += 1
        _requests_by_endpoint[endpoint] += 1
        _responses_by_status[str(status_code)] += 1
        _latency_sum_ms += duration_ms
        _latency_count += 1


def record_cache_hit() -> None:
    global _cache_hits
    with _lock:
        _cache_hits += 1


def record_cache_miss() -> None:
    global _cache_misses
    with _lock:
        _cache_misses += 1


def snapshot() -> dict:
    with _lock:
        avg_latency = (_latency_sum_ms / _latency_count) if _latency_count else 0.0
        return {
            "uptime_seconds": round(time.time() - _started_at, 1),
            "requests_total": _requests_total,
            "requests_by_endpoint": dict(_requests_by_endpoint),
            "responses_by_status": dict(_responses_by_status),
            "average_latency_ms": round(avg_latency, 1),
            "cache": {
                "hits": _cache_hits,
                "misses": _cache_misses,
            },
        }


def reset() -> None:
    """Reset all counters (used by tests)."""
    global _requests_total, _latency_sum_ms, _latency_count, _cache_hits, _cache_misses
    with _lock:
        _requests_total = 0
        _requests_by_endpoint.clear()
        _responses_by_status.clear()
        _latency_sum_ms = 0.0
        _latency_count = 0
        _cache_hits = 0
        _cache_misses = 0
