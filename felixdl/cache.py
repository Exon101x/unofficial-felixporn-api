"""Tiny async LRU + TTL cache, no external dependencies."""
from __future__ import annotations

import asyncio
import time
from collections import OrderedDict
from typing import TYPE_CHECKING, Any, Optional

from .config import settings

if TYPE_CHECKING:  # import cost only, no runtime cycle
    from .resolver import VideoInfo


class TTLCache:
    def __init__(self, max_entries: int = 2000) -> None:
        if max_entries < 0:
            raise ValueError("max_entries must be zero or a positive entry count")
        self._data: "OrderedDict[str, tuple[float, Any]]" = OrderedDict()
        self._max = max_entries
        self._lock = asyncio.Lock()

    async def get(self, key: str) -> Optional[Any]:
        async with self._lock:
            item = self._data.get(key)
            if item is None:
                return None
            expires_at, value = item
            if expires_at <= time.time():
                self._data.pop(key, None)
                return None
            self._data.move_to_end(key)
            return value

    async def set(self, key: str, value: Any, ttl: float) -> None:
        async with self._lock:
            self._data[key] = (time.time() + max(1.0, ttl), value)
            self._data.move_to_end(key)
            while len(self._data) > self._max:
                self._data.popitem(last=False)

    async def drop(self, key: str) -> None:
        async with self._lock:
            self._data.pop(key, None)

    async def size(self) -> int:
        async with self._lock:
            now = time.time()
            expired = [key for key, (expires_at, _) in self._data.items() if expires_at <= now]
            for key in expired:
                self._data.pop(key, None)
            return len(self._data)


def cache_ttl(info: "VideoInfo") -> Optional[float]:
    """Seconds a resolved video may stay cached. None means never cache it."""
    expiries = [q.expires_at for q in info.qualities if q.expires_at is not None]
    if not expiries:
        return float(settings.resolve_ttl)
    remaining = min(expiries) - time.time()
    # keep a safety margin so a link never dies mid-stream
    if remaining <= 600:
        return None
    # never cache past the CDN expiry; FELIX_RESOLVE_TTL above 6h is honoured
    cap = max(float(settings.resolve_ttl), 6 * 3600)
    return min(remaining - 600.0, cap)
