"""
In-memory keyword cache.

Prevents reloading taxonomy keywords from the DB on every classification request.

Design:
  - TTL-based expiry (default 5 minutes)
  - asyncio.Lock for safe concurrent access within the event loop
  - Double-checked locking: re-validates inside lock before loading
  - Module-level singleton: one cache instance per process
  - Explicit invalidate() for when taxonomy is updated

Usage in rule_engine.py:
    from app.engine.cache import get_cache
    keywords = await get_cache().get_or_load(db, load_keywords_fn)

Invalidate after taxonomy import or seed:
    from app.engine.cache import get_cache
    get_cache().invalidate()

Thread safety note:
  FastAPI runs on a single-threaded asyncio event loop.
  The asyncio.Lock is correct here — it prevents concurrent coroutines
  from triggering multiple simultaneous DB loads.
  If you move to a multi-threaded setup, replace with threading.Lock.
"""

import asyncio
import logging
import time
from typing import Callable, Coroutine, List, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from app.engine.models import KeywordRecord

logger = logging.getLogger(__name__)


class KeywordCache:
    """
    TTL-based in-memory cache for KeywordRecord objects.

    Parameters:
      ttl_seconds — how long cached keywords are considered fresh (default: 300s)
    """

    def __init__(self, ttl_seconds: int = 300) -> None:
        self._keywords: Optional[List[KeywordRecord]] = None
        self._loaded_at: float = 0.0
        self._ttl: int = ttl_seconds
        self._lock: asyncio.Lock = asyncio.Lock()
        self._load_count: int = 0

    def is_valid(self) -> bool:
        """True if cache holds data that is still within TTL."""
        if self._keywords is None:
            return False
        return (time.monotonic() - self._loaded_at) < self._ttl

    async def get_or_load(
        self,
        db: AsyncSession,
        loader: Callable[[AsyncSession], Coroutine],
    ) -> List[KeywordRecord]:
        """
        Return cached keywords if valid, otherwise call loader(db) to reload.

        Uses double-checked locking: the fast path (is_valid) runs without
        acquiring the lock. If the cache is stale, we acquire the lock and
        check again before loading (so only one coroutine reloads).
        """
        if self.is_valid():
            return self._keywords  # type: ignore[return-value]

        async with self._lock:
            # Re-check after acquiring lock — another coroutine may have
            # already reloaded between our first check and acquiring the lock.
            if self.is_valid():
                return self._keywords  # type: ignore[return-value]

            self._keywords = await loader(db)
            self._loaded_at = time.monotonic()
            self._load_count += 1
            logger.info(
                "Keyword cache reloaded: %d keywords (load #%d)",
                len(self._keywords),
                self._load_count,
            )

        return self._keywords  # type: ignore[return-value]

    def invalidate(self) -> None:
        """
        Force cache expiry. Next call to get_or_load() will reload from DB.
        Call this after any taxonomy update or seed operation.
        """
        self._keywords = None
        self._loaded_at = 0.0
        logger.info("Keyword cache invalidated.")

    @property
    def keyword_count(self) -> int:
        return len(self._keywords) if self._keywords else 0

    @property
    def age_seconds(self) -> float:
        if self._loaded_at == 0.0:
            return float("inf")
        return time.monotonic() - self._loaded_at


# ---------------------------------------------------------------
# Module-level singleton
# One cache per process, shared across all requests.
# ---------------------------------------------------------------

_cache = KeywordCache(ttl_seconds=300)


def get_cache() -> KeywordCache:
    """Return the module-level cache singleton."""
    return _cache
