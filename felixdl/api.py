"""Use felixdl inside another project.

`Api` holds one HTTP client and one resolve cache, so a loop of calls is fast
and closes cleanly. It reads the same settings as the server and it does not
import FastAPI.

    from felixdl import Api

    with Api() as api:                       # sync code
        info = api.resolve("spilt-milk")
        api.download(info, "clip.mp4", quality="1080")

    async with Api() as api:                 # async code
        info = await api.resolve("spilt-milk")
        async for chunk in api.stream(info, quality="720"):
            handle(chunk)
"""
from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass
from typing import Any, AsyncIterator, Callable, Optional

import httpx

from .cache import TTLCache, cache_ttl
from .config import settings
from .resolver import Quality, Resolver, UpstreamError, VideoInfo

#: called as progress(bytes_so_far, total_or_None)
Progress = Callable[[int, Optional[int]], None]

CHUNK_SIZE = 256 * 1024


@dataclass
class DownloadResult:
    """What `Api.download()` wrote to disk."""

    path: str
    bytes: int
    seconds: float
    quality: str
    complete: bool = True
    resumed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "bytes": self.bytes,
            "seconds": round(self.seconds, 3),
            "quality": self.quality,
            "complete": self.complete,
            "resumed": self.resumed,
        }


class Api:
    """Resolve, stream and save videos without the HTTP server.

    The object reads `felixdl.config.settings` the same way the server does,
    so `FELIX_PROXY`, the timeouts and the rest keep working. Close it when you
    are done, or use `with` / `async with`.
    """

    def __init__(
        self,
        *,
        cache_seconds: Optional[float] = None,
        max_cache: Optional[int] = None,
        chunk_size: int = CHUNK_SIZE,
        resolver: Optional[Resolver] = None,
    ) -> None:
        self.resolver = resolver or Resolver()
        self.cache = TTLCache(max_cache or settings.max_cache_entries)
        self.cache_seconds = cache_seconds
        self.chunk_size = max(1024, int(chunk_size))
        self._locks: dict[str, asyncio.Lock] = {}
        self._locks_guard = asyncio.Lock()

    # lifetime

    async def __aenter__(self) -> "Api":
        return self

    async def __aexit__(self, *_exc: object) -> None:
        await self.aclose()

    def __enter__(self) -> "Api":
        return self

    def __exit__(self, *_exc: object) -> None:
        self.close()

    async def aclose(self) -> None:
        await self.resolver.aclose()

    def close(self) -> None:
        """Close the client from sync code. Use `await aclose()` in async code."""
        _run(self.aclose)

    # resolve

    async def resolve(self, target: str | VideoInfo, *, force: bool = False) -> VideoInfo:
        """A page URL, slug or numeric id to a `VideoInfo`.

        The result is cached until the CDN links are close to their expiry, so
        a loop of calls does not fetch the page again.
        """
        if isinstance(target, VideoInfo):
            return target
        from .resolver import _normalise_target

        key = "v:" + _normalise_target(target)
        if not force:
            hit = await self._cache_hit(target, key)
            if hit is not None:
                return hit
        lock = await self._lock(key)
        async with lock:
            if not force:
                hit = await self._cache_hit(target, key)
                if hit is not None:
                    return hit
            info = await self.resolver.resolve(target)
            await self._store(info, key)
            return info

    async def browse(self, page: int = 1, query: Optional[str] = None) -> dict[str, Any]:
        """The latest videos, or a search, as a dict with `items` and `count`."""
        return await self.resolver.browse(page, query)

    # bytes

    async def stream(
        self,
        target: str | VideoInfo,
        quality: Optional[str] = None,
        *,
        offset: int = 0,
    ) -> AsyncIterator[bytes]:
        """Yield the file in chunks. `offset` starts at a byte position.

        A dead CDN link gets one fresh resolve before the error is raised.
        """
        if offset < 0:
            raise ValueError("offset must be zero or a positive byte count")
        info = await self._info(target)
        response = await self._open_once(info, quality, offset)
        try:
            async for chunk in response.aiter_bytes(self.chunk_size):
                yield chunk
        finally:
            await response.aclose()

    async def download(
        self,
        target: str | VideoInfo,
        path: str,
        quality: Optional[str] = None,
        *,
        limit: int = 0,
        progress: Optional[Progress] = None,
        resume: bool = False,
    ) -> DownloadResult:
        """Save one quality to `path`.

        `limit` caps the bytes written by this call. `resume` appends to an
        existing file when the CDN honours the byte range.
        """
        if limit < 0:
            raise ValueError("limit must be zero or a positive byte count")
        info = await self._info(target)
        pick = self._pick(info, quality)
        start = os.path.getsize(path) if resume and os.path.exists(path) else 0
        started = time.time()
        response = await self._open_once(info, quality, start)
        resumed = start > 0 and response.status_code == 206
        if start and not resumed:
            start = 0  # the CDN sent the whole file, so replace what is there
        total = int(response.headers.get("content-length") or 0)
        if total and resumed:
            total += start
        written = 0
        complete = True
        try:
            with open(path, "ab" if resumed else "wb") as handle:
                async for chunk in response.aiter_bytes(self.chunk_size):
                    if limit:
                        left = limit - written
                        if left <= 0:
                            complete = False
                            break
                        chunk = chunk[:left]
                    handle.write(chunk)
                    written += len(chunk)
                    if progress:
                        progress(written, total or None)
                    if limit and written >= limit:
                        complete = not total or start + written >= total
                        if not complete:
                            break
        finally:
            await response.aclose()
        on_disk = os.path.getsize(path)
        if complete and total and on_disk < total:
            complete = False
        return DownloadResult(
            path=path,
            bytes=on_disk,
            seconds=max(time.time() - started, 0.001),
            quality=pick.label,
            complete=complete,
            resumed=resumed,
        )

    # blocking forms, for code that does not use async

    def resolve_sync(self, target: str, *, force: bool = False) -> VideoInfo:
        async def call() -> VideoInfo:
            async with self._clone() as api:
                return await api.resolve(target, force=force)

        return _run(call)

    def download_sync(
        self,
        target: str | VideoInfo,
        path: str,
        quality: Optional[str] = None,
        *,
        limit: int = 0,
        progress: Optional[Progress] = None,
        resume: bool = False,
    ) -> DownloadResult:
        async def call() -> DownloadResult:
            async with self._clone() as api:
                return await api.download(
                    target,
                    path,
                    quality,
                    limit=limit,
                    progress=progress,
                    resume=resume,
                )

        return _run(call)

    # internals

    def _clone(self) -> "Api":
        """A fresh client for one blocking call, so no loop is reused."""
        return Api(
            cache_seconds=self.cache_seconds,
            max_cache=settings.max_cache_entries,
            chunk_size=self.chunk_size,
        )

    async def _info(self, target: str | VideoInfo) -> VideoInfo:
        return target if isinstance(target, VideoInfo) else await self.resolve(target)

    @staticmethod
    def _pick(info: VideoInfo, quality: Optional[str]) -> Quality:
        return info.pick(quality)

    async def _cache_hit(self, target: str, key: str) -> Optional[VideoInfo]:
        # a numeric id may be cached under its id when it was resolved by slug
        probe = [f"id:{target.strip()}"] if target.strip().isdigit() else []
        for probe_key in [*probe, key]:
            hit = await self.cache.get(probe_key)
            if hit is not None:
                return hit
        return None

    async def _store(self, info: VideoInfo, key: str) -> None:
        ttl = self.cache_seconds if self.cache_seconds is not None else cache_ttl(info)
        keys = [key, f"id:{info.id}"]
        if info.slug:
            keys.append(f"v:/video/{info.slug}/")
        if not ttl or ttl <= 0:
            for cache_key in keys:
                await self.cache.drop(cache_key)
            return
        for cache_key in keys:
            await self.cache.set(cache_key, info, ttl)

    async def _lock(self, key: str) -> asyncio.Lock:
        async with self._locks_guard:
            if len(self._locks) > 512:
                for dead in [k for k, lock in self._locks.items() if not lock.locked()]:
                    self._locks.pop(dead, None)
            lock = self._locks.get(key)
            if lock is None:
                lock = self._locks[key] = asyncio.Lock()
            return lock

    async def _open_once(
        self,
        info: VideoInfo,
        quality: Optional[str],
        offset: int,
    ) -> httpx.Response:
        """Open the CDN response, with one fresh resolve when the link is dead."""
        pick = self._pick(info, quality)
        try:
            return await self._open(pick, offset)
        except (httpx.HTTPError, UpstreamError):
            pass
        fresh = await self.resolve(self._retarget(info), force=True)
        return await self._open(self._pick(fresh, quality), offset)

    @staticmethod
    def _retarget(info: VideoInfo) -> str:
        return info.slug or info.id or info.page_url

    async def _open(self, quality: Quality, offset: int) -> httpx.Response:
        if not quality.cdn_url:
            raise UpstreamError("no CDN link for this quality")
        client = await self.resolver.client()
        headers = {
            "Accept": "*/*",
            "Accept-Encoding": "identity",
            "Referer": settings.base_url + "/",
        }
        if offset > 0:
            headers["Range"] = f"bytes={offset}-"
        request = client.build_request("GET", quality.cdn_url, headers=headers)
        response = await client.send(request, stream=True, follow_redirects=True)
        if response.status_code == 416 and offset:
            await response.aclose()
            raise UpstreamError(f"the file is shorter than {offset} bytes; nothing to resume")
        if response.status_code >= 400:
            code = response.status_code
            await response.aclose()
            raise UpstreamError(f"upstream returned HTTP {code}")
        return response


def _run(call):
    """Run one coroutine on a fresh loop, or say why that is not allowed."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(call())
    raise RuntimeError(
        "this call blocks; inside async code use 'await api.resolve(...)' "
        "or 'await api.download(...)'"
    )
