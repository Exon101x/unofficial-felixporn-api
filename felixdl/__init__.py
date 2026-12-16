"""felixdl - resolve felixporn video pages to direct CDN links.

Library use:

    import asyncio
    from felixdl import resolve

    info = asyncio.run(resolve("some-slug"))
    print(info.title, info.available())

Server use (needs the `server` extra):

    uvicorn felixdl.main:app
"""
from __future__ import annotations

import asyncio

__version__ = "1.0.2"

from .api import Api, DownloadResult
from .async_client import async_batch_download
from .resolver import NotFound, Quality, Resolver, UpstreamError, VideoInfo

__all__ = [
    "__version__",
    "Api",
    "DownloadResult",
    "NotFound",
    "Quality",
    "Resolver",
    "UpstreamError",
    "VideoInfo",
    "async_batch_download",
    "resolve",
    "resolve_sync",
]


async def resolve(target: str) -> VideoInfo:
    """Resolve a page URL, a slug or a numeric id to a `VideoInfo`.

    Opens one HTTP client, resolves the video, then closes the client.
    Use `Resolver` directly when you make many calls.
    """
    resolver = Resolver()
    try:
        return await resolver.resolve(target)
    finally:
        await resolver.aclose()


def resolve_sync(target: str) -> VideoInfo:
    """Blocking wrapper for `resolve`, for scripts that do not use async."""
    return asyncio.run(resolve(target))
