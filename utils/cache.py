"""
OCR result cache with two backends.

- InMemoryLRUCache (default): per-instance, size-bounded. Correct but cold on
  every new instance — fine for single-instance deployments.
- RedisCache (REDIS_URL set): shared across instances with a TTL, which is
  what a multi-instance / high-traffic deployment needs.

Both expose the same async get/put interface and store plain dicts (the
serializable fields of an OCRResult). Redis failures fail OPEN: a cache
outage degrades to "no cache", it never takes OCR down with it.
"""
import json
import threading
from collections import OrderedDict
from typing import Optional

from config.settings import settings
from logger import logger


class InMemoryLRUCache:
    """Size-bounded LRU. Thread-safe (extraction runs in worker threads)."""

    def __init__(self, max_entries: int):
        self._max_entries = max_entries
        self._data: "OrderedDict[str, dict]" = OrderedDict()
        self._lock = threading.Lock()

    async def get(self, key: str) -> Optional[dict]:
        with self._lock:
            value = self._data.get(key)
            if value is not None:
                self._data.move_to_end(key)
            return value

    async def put(self, key: str, value: dict) -> None:
        with self._lock:
            self._data[key] = value
            self._data.move_to_end(key)
            while len(self._data) > self._max_entries:
                self._data.popitem(last=False)

    def __len__(self) -> int:
        return len(self._data)


class RedisCache:
    """Redis-backed cache shared across instances. Fails open on errors."""

    def __init__(self, redis_url: str, ttl_seconds: int):
        # Imported lazily so redis is only required when actually configured.
        import redis.asyncio as redis_async

        self._client = redis_async.from_url(redis_url, decode_responses=True)
        self._ttl = ttl_seconds

    async def get(self, key: str) -> Optional[dict]:
        try:
            raw = await self._client.get(f"ocr:{key}")
            return json.loads(raw) if raw else None
        except Exception as e:
            logger.warning(f"Redis cache get failed (continuing without cache): {e}")
            return None

    async def put(self, key: str, value: dict) -> None:
        try:
            await self._client.set(f"ocr:{key}", json.dumps(value), ex=self._ttl)
        except Exception as e:
            logger.warning(f"Redis cache put failed (continuing without cache): {e}")


class DisabledCache:
    async def get(self, key: str) -> None:
        return None

    async def put(self, key: str, value: dict) -> None:
        return None


def build_cache():
    """Pick the cache backend from settings."""
    if settings.PRIVATE_PILOT:
        return DisabledCache()
    if settings.REDIS_URL:
        logger.info("Using Redis-backed OCR cache")
        return RedisCache(settings.REDIS_URL, settings.CACHE_TTL_SECONDS)
    return InMemoryLRUCache(settings.CACHE_MAX_ENTRIES)
